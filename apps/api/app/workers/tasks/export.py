"""导出任务：逐分镜渲染（Remotion）→ FFmpeg 拼接 → 上传 MinIO。

分镜级缓存按内容哈希命中：只修改一个分镜时，其余分镜直接复用已有片段（PRD §13「局部渲染」）。
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from datetime import UTC, datetime

from app.db.session import SessionLocal
from app.services import projects as svc
from app.services import render as render_service
from app.services.render import RenderError
from app.services.storage import get_storage
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


def _content_hash(payload: dict) -> str:
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()[:24]


async def _export(db, job) -> str:
    project = await svc.get_project(db, job.project_id, with_shots=True)
    shots = sorted(project.shots, key=lambda s: s.order_index)
    if not shots:
        raise RenderError("项目没有分镜，无法导出")

    total = len(shots)
    tmp_audio = render_service.renders_root() / "tmp" / "audio"
    tmp_audio.mkdir(parents=True, exist_ok=True)
    segments = []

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
            audio_path = render_service.make_silence(shot.duration, tmp_audio / f"{shot.id}.mp3")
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
        }
        digest = _content_hash(
            {
                "scene": shot.scene,
                "subtitles": subtitles,
                "audio": hashlib.sha1(audio_bytes).hexdigest(),
                "pipeline": render_service.RENDER_PIPELINE_VERSION,
            }
        )
        segment = render_service.shots_cache_dir() / f"{digest}.mp4"
        if not segment.exists():
            render_service.render_scene(props, segment)
        segments.append(segment)

    job.current_step = "拼接视频"
    job.progress = 0.96
    await db.commit()

    final_local = render_service.renders_root() / "projects" / project.id / f"{job.id}.mp4"
    render_service.concat_videos(segments, final_local)

    key = f"renders/{project.id}/{job.id}.mp4"
    get_storage().put_file(key, final_local, content_type="video/mp4")
    return key


async def _run(job_id: str) -> None:
    async with SessionLocal() as db:
        job = await svc.get_render_job(db, job_id)
        if job.status not in ("pending", "running"):
            return
        job.status = "running"
        job.current_step = "准备渲染"
        await db.commit()
        try:
            output_key = await _export(db, job)
        except Exception as error:  # noqa: BLE001 - 任务内任何异常都要落到任务状态上
            logger.exception("导出任务 %s 失败", job_id)
            job.status = "failed"
            job.error = str(error)[:2000]
            job.finished_at = datetime.now(UTC)
            await db.commit()
            return
        job.status = "succeeded"
        job.progress = 1.0
        job.current_step = "完成"
        job.output_key = output_key
        job.finished_at = datetime.now(UTC)
        project = await svc.get_project(db, job.project_id)
        project.status = "exported"
        await db.commit()


@celery_app.task(name="videomaker.export_project", bind=True)
def export_project(self, job_id: str) -> dict:
    asyncio.run(_run(job_id))
    return {"job_id": job_id, "retries": self.request.retries}
