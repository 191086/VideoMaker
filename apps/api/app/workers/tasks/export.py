"""导出任务：逐分镜渲染（Remotion）→ FFmpeg 拼接 → 上传 MinIO。

分镜级缓存按内容哈希命中：只修改一个分镜时，其余分镜直接复用已有片段（PRD §13「局部渲染」）。
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select

from app.core.config import get_settings
from app.core.transitions import plan_transitions
from app.db.session import SessionLocal
from app.models import Asset, RenderJob
from app.services import metrics as metrics_service
from app.services import projects as svc
from app.services import render as render_service
from app.services.render import RenderError
from app.services.storage import get_storage
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)

# 进度刻度：片段渲染阶段占 0 → 0.95，拼接转场 0.96，响度 / 上传收尾 1.0。
_SEGMENT_PROGRESS_CAP = 0.95


class _Aborted(Exception):
    """前一项渲染失败后，排队任务跳过渲染的内部信号（统一取消时被吞掉）。"""


async def render_pending(
    pending: list,
    *,
    job_id: str,
    parallel: int,
    base_progress: float,
    session_factory=SessionLocal,
) -> None:
    """有界并行渲染缓存未命中的片段，按独立 session 汇报进度。

    每个渲染任务结束后用自己新建的 session 读改任务行：并行任务共用外层 AsyncSession
    会交错提交同一事务（审查 M8）。gather 任何一项失败时统一取消并等完其余任务再抛出，
    不留后台任务写库；进度公式是 起点 + 已完成数 × 每片段刻度（此前按 parallel 均摊，
    完成总数算出来不对）。
    """
    semaphore = asyncio.Semaphore(max(1, parallel))
    rendered = 0
    aborted = False
    step = max(0.0, (_SEGMENT_PROGRESS_CAP - base_progress)) / len(pending)

    async def render_one(item) -> None:
        nonlocal rendered, aborted
        shot, props, segment = item
        async with semaphore:
            # 前一项失败后不再启动新的渲染：aborted 在信号量释放（__aexit__）之前置位，
            # 已经排队的任务拿到信号量时会看到它，不会「取消竞争」里多渲染一个片段。
            if aborted:
                raise _Aborted
            try:
                await asyncio.to_thread(render_service.render_scene, props, segment)
            except BaseException:
                aborted = True
                raise
        rendered += 1
        count, progress = (
            rendered,
            min(_SEGMENT_PROGRESS_CAP, round(base_progress + rendered * step, 3)),
        )
        async with session_factory() as session:
            row = await session.get(RenderJob, job_id)
            if row is not None:
                row.current_step = f"渲染分镜 {count}/{len(pending)} 完成"
                row.progress = progress
                await session.commit()

    tasks = [asyncio.ensure_future(render_one(item)) for item in pending]
    try:
        await asyncio.gather(*tasks)
    except BaseException:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        raise


async def _music_plan(db, project, final_local):
    """按成片的实际时长与素材时长算混音参数（纯逻辑在 core.music，可单测）。"""
    from app.core.music import mix_plan

    music = project.music or {}
    asset = await db.scalar(
        select(Asset).where(Asset.project_id == project.id, Asset.key == music.get("key"))
    )
    source_duration = float(asset.duration or 0)
    if source_duration <= 0:
        # 老素材没有存时长：用 ffprobe 现场读。
        tmp = render_service.renders_root() / "tmp" / "music"
        tmp.mkdir(parents=True, exist_ok=True)
        local = tmp / Path(music["key"]).name
        local.write_bytes(get_storage().get_bytes(music["key"]))
        source_duration = render_service.probe_media_duration(local)
    total = render_service.probe_video(final_local).get("format", {}).get("duration")
    return mix_plan(music, total=float(total or 0), source_duration=source_duration)


def _content_hash(payload: dict) -> str:
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()[:24]


async def _export(db, job) -> tuple[str, Path]:
    project = await svc.get_project(db, job.project_id, with_shots=True)
    shots = sorted(project.shots, key=lambda s: s.order_index)
    if not shots:
        raise RenderError("项目没有分镜，无法导出")

    total = len(shots)
    tmp_audio = render_service.renders_root() / "tmp" / "audio"
    tmp_audio.mkdir(parents=True, exist_ok=True)
    # 陈旧的临时产物（上次导出残留、写坏的片段缓存）在导出开始清掉：只删超过一天的
    # 文件，并发进行中的导出或单镜渲染不受影响。
    await asyncio.to_thread(render_service.cleanup_tmp)
    segments = []
    pending: list[tuple[object, dict, Path]] = []

    for index, shot in enumerate(shots, start=1):
        job.current_step = f"渲染分镜 {index}/{total}：{shot.title}"
        job.progress = round((index - 1) / total * 0.95, 3)
        await db.commit()

        if not shot.scene or shot.dsl_status != "ok":
            raise RenderError(f"分镜「{shot.title}」没有有效场景，请先生成或修复后再导出")

        if shot.audio_key:
            audio_path = await svc.read_shot_audio(shot, tmp_audio)
            audio_bytes = audio_path.read_bytes()
        elif shot.narration.strip():
            await svc.synthesize_shot(shot, voice=None)
            await db.commit()
            audio_path = await svc.read_shot_audio(shot, tmp_audio)
            audio_bytes = audio_path.read_bytes()
        else:
            # 静音文件与配音缓存区分开：read_shot_audio 的缓存名带 audio_key 哈希，
            # 这里不能占同一个名字（先静音导出、后配音再导出会装进静音）。
            audio_path = render_service.make_silence(
                shot.duration, tmp_audio / f"{shot.id}-silence-{shot.duration:.2f}.mp3"
            )
            audio_bytes = audio_path.read_bytes()

        audio_src = render_service.install_audio_for_render(shot.id, audio_bytes)
        # 场景引用的媒体库对象（Manim 片段、素材视频 / 图片）要先放进 Remotion 的静态目录。
        render_service.install_media_for_render(shot.scene)
        subtitles = shot.subtitles or []
        props = {
            "scene": shot.scene,
            "audioSrc": audio_src,
            "subtitles": subtitles,
            "narrationCues": shot.narration_cues or [],
            "subtitleStyle": project.subtitle_style or None,
        }
        digest = _content_hash(
            {
                "scene": shot.scene,
                "subtitles": subtitles,
                "audio": hashlib.sha1(audio_bytes).hexdigest(),
                "subtitleStyle": project.subtitle_style,
                "pipeline": render_service.RENDER_PIPELINE_VERSION,
            }
        )
        segment = render_service.shots_cache_dir() / f"{digest}.mp4"
        if not segment.exists():
            pending.append((shot, props, segment))
        segments.append(segment)

    # 渲染性能（PRD §12）：需要真正渲染的片段按有界并行跑（Remotion 每镜一个进程，
    # 进程数由 render_parallel 限制，进程内部还有 render_concurrency 路分片）。静态资源
    # 同步按文件 key 落盘（不同镜不同名、同名同内容），并行写没有冲突；AsyncSession
    # 不进线程、也不跨并发任务共用——每个任务用独立 session 写进度。
    if pending:
        parallel = max(1, min(get_settings().render_parallel, len(pending)))
        base_progress = float(job.progress or 0.0)
        await render_pending(
            pending,
            job_id=job.id,
            parallel=parallel,
            base_progress=base_progress,
        )

    # 每镜的入场转场（脚本给在 Shot.transition、写进 scene.transition）在拼接时合成；
    # 片段长度 = 帧数 / 帧率，与 Remotion 合成的 durationInFrames 一致。
    scenes = [shot.scene or {} for shot in shots]
    lengths = [
        render_service.still_frame_count(scene) / render_service.RENDER_FPS for scene in scenes
    ]
    transitions = plan_transitions(lengths, scenes)

    job.current_step = "合成转场并拼接视频" if any(transitions) else "拼接视频"
    job.progress = 0.96
    await db.commit()

    final_local = render_service.renders_root() / "projects" / project.id / f"{job.id}.mp4"
    # 画布随项目的输出比例走（竖屏 1080×1920、横屏 1920×1080）：场景里都带着，取第一个即可。
    canvas = scenes[0].get("canvas") or project.settings or {}
    render_service.concat_videos(
        segments,
        final_local,
        lengths=lengths,
        transitions=transitions,
        size=(int(canvas.get("width") or 1080), int(canvas.get("height") or 1920)),
    )

    # 背景音乐（PRD §5.7.3）：拼接完成后整片混入（音频素材从存储读出），视频流 copy 只重编码音频。
    if project.music:
        plan = await _music_plan(db, project, final_local)
        if plan is not None:
            job.current_step = "混入背景音乐"
            await db.commit()
            tmp_music = render_service.renders_root() / "tmp" / "music"
            tmp_music.mkdir(parents=True, exist_ok=True)
            music_local = tmp_music / Path(project.music["key"]).name
            music_local.write_bytes(get_storage().get_bytes(project.music["key"]))
            with_music = final_local.with_name(f"{job.id}.music.mp4")
            render_service.mix_music(final_local, music_local, plan, with_music)
            with_music.replace(final_local)

    # 统一响度（PRD 第三阶段）：EBU R128 -16 LUFS，有 BGM 与没有 BGM 的成片同一响度。
    job.current_step = "统一响度"
    await db.commit()
    await asyncio.to_thread(render_service.normalize_loudness, final_local)

    key = f"renders/{project.id}/{job.id}.mp4"
    get_storage().put_file(key, final_local, content_type="video/mp4")
    return key, final_local


async def _run(job_id: str) -> None:
    async with SessionLocal() as db:
        job = await svc.get_render_job(db, job_id)
        if job.status not in ("pending", "running"):
            return
        job.status = "running"
        job.current_step = "准备渲染"
        await db.commit()
        try:
            output_key, final_local = await _export(db, job)
        except Exception as error:  # noqa: BLE001 - 任务内任何异常都要落到任务状态上
            logger.exception("导出任务 %s 失败", job_id)
            job.status = "failed"
            job.error = str(error)[:2000]
            job.finished_at = datetime.now(UTC)
            await db.commit()
            return
        # 成片质量检测（PRD 第三阶段）：黑帧 / 静音 / 规格在真实导出后探测，问题清单存任务上。
        # 探测失败不影响已成功的导出（与封面同策略）。
        try:
            job.qc = await asyncio.to_thread(render_service.run_video_qc, final_local)
        except Exception as error:  # noqa: BLE001 - 质量检测是附加产物
            logger.warning("成片质量检测失败：%s", error)
        job.status = "succeeded"
        job.progress = 1.0
        job.current_step = "完成"
        job.output_key = output_key
        job.finished_at = datetime.now(UTC)
        project = await svc.get_project(db, job.project_id)
        project.status = "exported"
        await metrics_service.record(
            db,
            project_id=project.id,
            kind="export_succeeded",
            value=render_service.probe_media_duration(final_local),
        )
        # 成片首帧作为项目封面；失败只记日志，不影响已经成功的导出。
        try:
            cover = render_service.extract_cover(final_local, final_local.with_suffix(".cover.jpg"))
            project.cover_key = get_storage().put_file(
                f"covers/{project.id}/{job.id}.jpg", cover, content_type="image/jpeg"
            )
        except Exception as error:  # noqa: BLE001 - 封面是附加产物
            logger.warning("导出任务 %s 生成封面失败：%s", job_id, error)
        await db.commit()


@celery_app.task(name="videomaker.export_project", bind=True)
def export_project(self, job_id: str) -> dict:
    asyncio.run(_run(job_id))
    return {"job_id": job_id, "retries": self.request.retries}
