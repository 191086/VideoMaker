"""批量配音任务（ai_jobs kind=tts）的集成测试（走查 #3 Part B §4）。

调度循环用可控假合成管线真跑：synthesize_speech 换成可停闸（等待中可被取消）、可在
第 N 镜抛 TTSError 的假实现；探测与补留白走 conftest 的 async 假实现（步骤推进真实
可见）；对象存储是内存实现。测试与调度循环共用同一条测试连接：靠「闸门停住 /
await 任务完成」保证同一时刻只有一个会话在用连接。需要在停闸期间做库内操作（取消、
观察明细）的测试用 on_park——它跑在单元协程内：先让出若干拍等调度循环消费掉 on_step
的 wake、把步骤落库并回到等待，再做自己的库内操作；与调度循环并发的会话使用会打碎
共享连接上的保存点。任务结束后读库前 expire_all()：调度循环是另一个会话在写库，
测试会话的身份映射里可能缓存着旧对象。真实 edge-tts / ffmpeg / MinIO 由人工验收
覆盖；async 子进程辅助函数（超时 kill / 取消 kill）由 tests/unit/test_tts_subprocess.py
覆盖。
"""

import asyncio

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AiJob, MetricEvent, Project, Shot
from app.services import ai_jobs as ai_jobs_service
from app.services import tts as tts_service
from app.services.tts import TTSError

# ---------------------------------------------------------------------------
# 可控假合成管线与运行夹具
# ---------------------------------------------------------------------------


async def _wait_for_scheduler_idle() -> None:
    """等调度循环消费掉 on_step 的 wake、把步骤落库并回到等待（无事务挂着）。

    必须用真实的 sleep：sleep(0) 只让出一次事件循环，不等数据库的网络往返，桩会在
    调度循环的保存点还开着时碰共享连接，把保存点状态弄坏。本地回环上提交在毫秒级，
    0.3 秒是保守界。
    """
    await asyncio.sleep(0.3)


class FakeSynth:
    """可控假合成：记录每镜调用；第 N 次（1-based）调用可停闸（等待中可被取消）、
    可抛 TTSError。停闸时先执行 on_park（见模块 docstring 的串行化约定）。
    步骤推进（探测 / 补留白 / 上传）走 conftest 的 async 假实现。"""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.error_at: int | None = None
        self.error = TTSError("合成超时")
        self.park_at: int | None = None
        self.on_park = None
        self.gate = asyncio.Event()
        self.entered = asyncio.Event()

    async def __call__(self, text, voice, out_path, *, rate="+0%", volume="+0%", pitch="+0Hz"):
        self.calls.append(text)
        out_path.write_bytes(b"ID3fake-audio")
        if self.park_at is not None and len(self.calls) >= self.park_at:
            self.entered.set()
            if self.on_park is not None:
                await _wait_for_scheduler_idle()
                await self.on_park()
            await self.gate.wait()
        if self.error_at is not None and len(self.calls) >= self.error_at:
            raise self.error
        return tts_service.SpeechResult(
            words=[tts_service.WordCue(start=0.2, end=1.0, text=text[:4])],
        )


@pytest.fixture
def fake_synth(monkeypatch) -> FakeSynth:
    synth = FakeSynth()
    monkeypatch.setattr(tts_service, "synthesize_speech", synth)
    return synth


@pytest.fixture
def job_runner(db_connection, monkeypatch) -> None:
    """调度循环的会话绑定到测试事务所在的连接（同 test_ai_jobs_api.py 的同名夹具）。"""

    def factory():
        return AsyncSession(
            bind=db_connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
        )

    monkeypatch.setattr(ai_jobs_service, "_open_session", factory)


async def _add_shot(client: AsyncClient, project_id: str, **payload) -> dict:
    response = await client.post(f"/api/projects/{project_id}/shots", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


async def _give_audio(db: AsyncSession, shot_id: str, key: str = "tts/preexisting.mp3") -> None:
    """直接给分镜写上配音元数据，绕过 edge-tts 与 MinIO（mode=missing 会跳过它）。"""
    shot = await db.get(Shot, shot_id)
    shot.audio_key = key
    shot.audio_duration = 3.0
    shot.voice = "zh-CN-XiaoxiaoNeural"
    await db.commit()


async def _start_tts(client: AsyncClient, project_id: str, **payload) -> dict:
    response = await client.post(
        f"/api/projects/{project_id}/ai-jobs", json={"kind": "tts", **payload}
    )
    assert response.status_code == 202, response.text
    return response.json()


async def _await_job(job_id: str) -> None:
    """等调度协程退出（此刻测试不占用连接，调度循环独占它）。"""
    handle = ai_jobs_service._handles.get(job_id)
    assert handle is not None and handle.task is not None, "任务句柄已被清理或未启动"
    await asyncio.wait_for(handle.task, timeout=15)


async def _job_by_id(client: AsyncClient, job_id: str) -> dict:
    response = await client.get(f"/api/ai-jobs/{job_id}")
    assert response.status_code == 200, response.text
    return response.json()


async def _shots(db: AsyncSession) -> list[Shot]:
    """按当前库内容取分镜（populate_existing：测试会话的身份映射里可能缓存着
    任务开始前的旧对象，调度循环是另一个会话在写库）。"""
    rows = await db.execute(
        select(Shot).order_by(Shot.order_index).execution_options(populate_existing=True)
    )
    return list(rows.scalars())


# ---------------------------------------------------------------------------
# 发起校验：用户输入错误在发起时就报 400，不留到任务里失败
# ---------------------------------------------------------------------------


async def test_start_rejects_unknown_shot_ids_and_bad_style(client: AsyncClient, project: dict):
    too_many = await client.post(
        f"/api/projects/{project['id']}/ai-jobs", json={"kind": "tts", "shot_ids": ["nope"]}
    )
    assert too_many.status_code == 400
    assert "分镜不存在" in too_many.json()["detail"]

    bad_style = await client.post(
        f"/api/projects/{project['id']}/ai-jobs", json={"kind": "tts", "style": "whisper"}
    )
    assert bad_style.status_code == 400
    assert "不支持的配音风格" in bad_style.json()["detail"]

    missing = await client.post("/api/projects/missing/ai-jobs", json={"kind": "tts"})
    assert missing.status_code == 404


# ---------------------------------------------------------------------------
# 挑选镜头：默认 missing 只配未配音镜头，all 是整批重配
# ---------------------------------------------------------------------------


async def test_default_mode_voices_only_shots_without_audio(
    client: AsyncClient, db: AsyncSession, project: dict, job_runner: None, fake_synth: FakeSynth
) -> None:
    first = await _add_shot(client, project["id"], narration="第一镜的旁白。", duration=3)
    second = await _add_shot(client, project["id"], narration="第二镜的旁白。")
    third = await _add_shot(client, project["id"], narration="第三镜的旁白。")
    await _give_audio(db, first["id"])
    # 把项目时长写旧：终态收尾的重算必须把它纠正回分镜时长之和（此前失败路径被跳过）。
    project_row = await db.get(Project, project["id"])
    project_row.duration = 1.0
    await db.commit()

    job = await _start_tts(client, project["id"])
    await _await_job(job["id"])

    body = await _job_by_id(client, job["id"])
    assert body["status"] == "succeeded"
    assert body["phase"] == "finalize"
    assert (body["done"], body["total"]) == (2, 2)
    assert body["progress"] == 1.0
    assert body["shots_ok"] == 2
    assert body["result"] == {"voiced": 2, "total": 2, "failed_shot": None}
    assert [shot["status"] for shot in body["shots"]] == ["ok", "ok"]
    # 目标口径：只配了没配音的两镜，已配音的第一镜不在明细里、也没有重新合成。
    assert fake_synth.calls == ["第二镜的旁白。", "第三镜的旁白。"]
    assert [shot["shot_id"] for shot in body["shots"]] == [second["id"], third["id"]]

    db.expire_all()  # 调度循环是另一个会话在写库
    rows = {row.id: row for row in await _shots(db)}
    assert rows[first["id"]].audio_key == "tts/preexisting.mp3"  # 原配音不动
    assert rows[second["id"]].audio_key and rows[second["id"]].audio_key.startswith("tts/")
    assert rows[third["id"]].audio_key.startswith("tts/")
    # 终态收尾：项目时长重算回分镜之和，指标照记。
    detail = (await client.get(f"/api/projects/{project['id']}")).json()
    assert detail["duration"] == sum(shot["duration"] for shot in detail["shots"])
    metrics = await db.scalar(
        select(func.count()).select_from(MetricEvent).where(MetricEvent.kind == "tts_generated")
    )
    assert metrics == 1


async def test_job_with_no_pending_shots_succeeds_immediately(
    client: AsyncClient, db: AsyncSession, project: dict, job_runner: None, fake_synth: FakeSynth
) -> None:
    shot = await _add_shot(client, project["id"], narration="已经有配音的旁白。")
    await _give_audio(db, shot["id"])

    job = await _start_tts(client, project["id"])
    await _await_job(job["id"])

    body = await _job_by_id(client, job["id"])
    assert body["status"] == "succeeded"
    assert (body["done"], body["total"]) == (0, 0)
    assert body["progress"] == 1.0
    assert body["shots"] == []
    assert body["result"] == {"voiced": 0, "total": 0, "failed_shot": None}
    assert fake_synth.calls == []


async def test_empty_narration_shots_are_not_targeted(
    client: AsyncClient, db: AsyncSession, project: dict, job_runner: None, fake_synth: FakeSynth
) -> None:
    await _add_shot(client, project["id"], narration="有声旁白。")
    silent = await _add_shot(client, project["id"], narration="   ")

    job = await _start_tts(client, project["id"])
    await _await_job(job["id"])

    body = await _job_by_id(client, job["id"])
    assert body["status"] == "succeeded"
    assert body["total"] == 1
    assert [shot["shot_id"] for shot in body["shots"]] != [silent["id"]]
    row = await db.get(Shot, silent["id"])
    assert row.audio_key is None


async def test_mode_all_revoices_every_shot(
    client: AsyncClient, db: AsyncSession, project: dict, job_runner: None, fake_synth: FakeSynth
) -> None:
    first = await _add_shot(client, project["id"], narration="第一镜的旁白。")
    await _add_shot(client, project["id"], narration="第二镜的旁白。")
    await _give_audio(db, first["id"])
    old_keys = {row.id: row.audio_key for row in await _shots(db)}

    job = await _start_tts(client, project["id"], mode="all")
    await _await_job(job["id"])

    body = await _job_by_id(client, job["id"])
    assert body["status"] == "succeeded"
    assert (body["done"], body["total"]) == (2, 2)
    assert body["result"] == {"voiced": 2, "total": 2, "failed_shot": None}
    assert fake_synth.calls == ["第一镜的旁白。", "第二镜的旁白。"]
    rows = {row.id: row for row in await _shots(db)}
    assert rows[first["id"]].audio_key != old_keys[first["id"]]  # 整批重配：换了新音频


async def test_shot_ids_narrow_the_scope(
    client: AsyncClient, db: AsyncSession, project: dict, job_runner: None, fake_synth: FakeSynth
) -> None:
    first = await _add_shot(client, project["id"], narration="第一镜的旁白。")
    second = await _add_shot(client, project["id"], narration="第二镜的旁白。")
    await _add_shot(client, project["id"], narration="第三镜的旁白。")

    job = await _start_tts(client, project["id"], shot_ids=[first["id"], second["id"]])
    await _await_job(job["id"])

    body = await _job_by_id(client, job["id"])
    assert body["status"] == "succeeded"
    assert body["total"] == 2
    assert fake_synth.calls == ["第一镜的旁白。", "第二镜的旁白。"]
    rows = {row.id: row for row in await _shots(db)}
    assert rows[first["id"]].audio_key and rows[second["id"]].audio_key


# ---------------------------------------------------------------------------
# 步骤明细：shots[] 的 step 与 current_step 的「（补留白）」
# ---------------------------------------------------------------------------


async def test_step_detail_is_visible_midflight_and_persisted(
    client: AsyncClient,
    db: AsyncSession,
    project: dict,
    job_runner: None,
    fake_synth: FakeSynth,
    monkeypatch,
) -> None:
    """内容模板带叙事留白：一镜内部的「补留白」步骤在任务进行中即可被轮询到；
    完成后明细保留最后执行的步骤（上传）。"""
    from app.core.templates import silence_for_shot

    assert silence_for_shot((0.8, 0.8), 0, 2) == (0.8, 0.0)  # concept 模板：首镜留白
    await client.patch(f"/api/projects/{project['id']}", json={"template_key": "concept"})
    first = await _add_shot(client, project["id"], narration="第一镜的旁白。")
    await _add_shot(client, project["id"], narration="第二镜的旁白。")

    pad_gate = asyncio.Event()
    pad_entered = asyncio.Event()
    observed_done = asyncio.Event()
    observed: dict = {}
    job_ref: dict[str, str] = {}

    async def parking_pad(path, lead, tail, source_duration):
        pad_entered.set()
        await _wait_for_scheduler_idle()
        async with ai_jobs_service._open_session() as session:
            job_row = await session.get(AiJob, job_ref["id"])
            detail = job_row.detail if isinstance(job_row.detail, dict) else {}
            observed.update(
                status=job_row.status,
                phase=detail.get("phase"),
                done=detail.get("done"),
                total=detail.get("total"),
                current_step=job_row.current_step,
                shots=detail.get("shots"),
            )
        observed_done.set()
        await pad_gate.wait()
        return source_duration + lead + tail

    monkeypatch.setattr(tts_service, "apply_silence", parking_pad)

    job = await _start_tts(client, project["id"])
    job_ref["id"] = job["id"]
    await asyncio.wait_for(observed_done.wait(), timeout=5)

    assert observed["status"] == "running"
    assert observed["phase"] == "tts"
    assert observed["done"] == 0 and observed["total"] == 2
    assert observed["current_step"] == f"配音 1/2：{first['title']}（补留白）"
    assert observed["shots"][0]["status"] == "running"
    assert observed["shots"][0]["step"] == "补留白"
    assert observed["shots"][1]["status"] == "pending"

    pad_gate.set()
    await _await_job(job["id"])

    body = await _job_by_id(client, job["id"])
    assert body["status"] == "succeeded"
    assert body["phase"] == "finalize"
    assert all(shot["status"] == "ok" and shot["step"] == "上传" for shot in body["shots"])
    # 首镜按节拍补了留白：词级时间戳整体平移（与同步配音同一口径）。
    db.expire_all()
    row = await db.get(Shot, first["id"])
    assert row.audio_duration == 4.2 + 0.8
    assert row.narration_cues[0]["start"] == 1.0


# ---------------------------------------------------------------------------
# 取消：中断当前镜头工作单元，该镜不写库；已提交镜头保留；续跑只补剩余
# ---------------------------------------------------------------------------


async def test_cancel_midway_interrupts_unit_and_resume_only_missing(
    client: AsyncClient, db: AsyncSession, project: dict, job_runner: None, fake_synth: FakeSynth
) -> None:
    first = await _add_shot(client, project["id"], narration="第一镜的旁白。", duration=3)
    second = await _add_shot(client, project["id"], narration="第二镜的旁白。")
    third = await _add_shot(client, project["id"], narration="第三镜的旁白。")

    job_ref: dict[str, str] = {}

    async def cancel_from_within() -> None:
        """第 2 镜的合成在途时取消（库内标记 + 句柄通知）：中断工作单元，
        假合成的停闸等待直接收到取消。"""
        async with ai_jobs_service._open_session() as session:
            await session.execute(
                update(AiJob)
                .where(
                    AiJob.id == job_ref["id"],
                    AiJob.status.in_(ai_jobs_service.ACTIVE_STATUSES),
                )
                .values(cancel_requested_at=func.now())
            )
            await session.commit()
        ai_jobs_service._handles[job_ref["id"]].request_cancel()

    fake_synth.park_at = 2
    fake_synth.on_park = cancel_from_within
    job = await _start_tts(client, project["id"])
    job_ref["id"] = job["id"]
    await _await_job(job["id"])

    body = await _job_by_id(client, job["id"])
    assert body["status"] == "cancelled"
    assert body["cancel_requested"] is True
    assert body["done"] == 1
    assert [shot["status"] for shot in body["shots"]] == ["ok", "cancelled", "cancelled"]

    db.expire_all()
    rows = {row.id: row for row in await _shots(db)}
    assert rows[first["id"]].audio_key.startswith("tts/")  # 已提交镜头保留
    assert rows[second["id"]].audio_key is None  # 被取消的镜头不写库
    assert rows[third["id"]].audio_key is None

    # 取消相当于暂停：马上重发即续跑（missing 口径），不重配已完成镜头。
    fake_synth.park_at = None
    resumed = await _start_tts(client, project["id"])
    await _await_job(resumed["id"])

    body = await _job_by_id(client, resumed["id"])
    assert body["status"] == "succeeded"
    assert body["result"] == {"voiced": 2, "total": 2, "failed_shot": None}
    # 续跑只补没写库的镜头：已提交的第一镜不重配；被取消的第二镜（在途、没写库）
    # 与还没开始的第三镜再次瞄准。
    assert fake_synth.calls == [
        "第一镜的旁白。",  # 被取消任务里已提交的一镜
        "第二镜的旁白。",  # 被取消任务里的在途一镜（取消时没写库）
        "第二镜的旁白。",  # 续跑重试
        "第三镜的旁白。",
    ]
    rows = {row.id: row for row in await _shots(db)}
    assert rows[second["id"]].audio_key.startswith("tts/")
    assert rows[third["id"]].audio_key.startswith("tts/")


# ---------------------------------------------------------------------------
# 失败：任一镜失败即中止，错误写明第几镜；已提交保留；续跑不重配；终态照算时长与指标
# ---------------------------------------------------------------------------


async def test_failure_aborts_task_and_resume_continues(
    client: AsyncClient, db: AsyncSession, project: dict, job_runner: None, fake_synth: FakeSynth
) -> None:
    await _add_shot(client, project["id"], narration="第一镜的旁白。", duration=3)
    await _add_shot(client, project["id"], narration="第二镜的旁白。", duration=3)
    await _add_shot(client, project["id"], narration="第三镜的旁白。", duration=3)
    fourth = await _add_shot(client, project["id"], narration="第四镜的旁白。")

    fake_synth.error_at = 3
    job = await _start_tts(client, project["id"])
    await _await_job(job["id"])

    body = await _job_by_id(client, job["id"])
    assert body["status"] == "failed"
    assert body["error_code"] == "tts_error"
    assert body["error"] == "第 3 镜配音失败：合成超时"
    assert body["result"] == {"voiced": 2, "total": 4, "failed_shot": 3}
    assert body["shots_ok"] == 2
    assert [shot["status"] for shot in body["shots"]] == ["ok", "ok", "error", "skipped"]
    assert body["shots"][2]["step"] == "合成"  # 明细记录卡在哪一步
    assert body["current_step"] is None

    db.expire_all()  # 调度循环是另一个会话在写库
    rows = {row.id: row for row in await _shots(db)}
    voiced = [row for row in rows.values() if row.audio_key]
    assert len(voiced) == 2
    assert rows[fourth["id"]].audio_key is None
    # 终态一律重算项目时长并记指标（此前失败时这两步被跳过）：已提交的两镜被拉长到 5 秒。
    detail = (await client.get(f"/api/projects/{project['id']}")).json()
    assert [shot["duration"] for shot in detail["shots"]] == [5, 5, 3, 8]
    assert detail["duration"] == sum(shot["duration"] for shot in detail["shots"])
    event = (
        await db.execute(select(MetricEvent).where(MetricEvent.kind == "tts_generated").limit(1))
    ).scalar_one()
    assert event.value == 2.0

    # 续跑（missing 口径）：只补剩余两镜，不重配已提交的。
    fake_synth.error_at = None
    resumed = await _start_tts(client, project["id"])
    await _await_job(resumed["id"])

    body = await _job_by_id(client, resumed["id"])
    assert body["status"] == "succeeded"
    assert body["result"] == {"voiced": 2, "total": 2, "failed_shot": None}
    # 第 4 次调用是续跑重试第三镜（上次合成失败没写库，missing 口径再次瞄准它）。
    assert fake_synth.calls == [
        "第一镜的旁白。",
        "第二镜的旁白。",
        "第三镜的旁白。",  # 失败任务的合成尝试（第 3 镜抛错）
        "第三镜的旁白。",  # 续跑重试
        "第四镜的旁白。",
    ]


# ---------------------------------------------------------------------------
# 超时：合成超过 tts_timeout 按 TTSError 中止任务（真实 synthesize_speech + 假 edge-tts）
# ---------------------------------------------------------------------------


async def test_synthesize_timeout_fails_the_task(
    client: AsyncClient, db: AsyncSession, project: dict, job_runner: None, monkeypatch
) -> None:
    """合成挂死：真实 synthesize_speech 的 wait_for 到时 → TTSError → 任务 failed +
    tts_error，明细记录卡在合成。不 mock 被测单元本身（只换掉外部 edge-tts）。"""

    class HangingCommunicate:
        def __init__(self, *args, **kwargs) -> None: ...

        async def stream(self):
            await asyncio.sleep(3600)
            yield {}  # pragma: no cover - 永远到不了这里

    monkeypatch.setattr(tts_service.edge_tts, "Communicate", HangingCommunicate)
    settings = tts_service.get_settings().model_copy(update={"tts_timeout": 0.2})
    monkeypatch.setattr(tts_service, "get_settings", lambda: settings)

    await _add_shot(client, project["id"], narration="第一镜的旁白。")
    job = await _start_tts(client, project["id"])
    await _await_job(job["id"])

    body = await _job_by_id(client, job["id"])
    assert body["status"] == "failed"
    assert body["error_code"] == "tts_error"
    assert "第 1 镜配音失败" in body["error"]
    assert "合成超时" in body["error"]
    assert body["result"]["failed_shot"] == 1
    assert body["result"]["voiced"] == 0
    assert [shot["status"] for shot in body["shots"]] == ["error"]
    assert body["shots"][0]["step"] == "合成"
