"""AI 任务纯逻辑的单测：进度换算、步骤文案、契约展开与取消/冲突原语（不依赖数据库）。"""

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from sqlalchemy.exc import IntegrityError

from app.models import AiJob
from app.schemas.api import AiJobCreate
from app.services import ai_jobs as ai_jobs_service
from app.services.ai_jobs import ai_job_out, progress_ratio, shot_step_label, tts_step_label


def test_progress_ratio_counts_completed_over_total() -> None:
    assert progress_ratio(0, 8) == 0.0
    assert progress_ratio(3, 8) == 0.375
    assert progress_ratio(8, 8) == 1.0


def test_progress_ratio_is_complete_when_there_is_nothing_to_do() -> None:
    # 没有待生成镜头时任务立即成功：0/0 按 1.0 计。
    assert progress_ratio(0, 0) == 1.0


def test_shot_step_label_shows_shot_and_title() -> None:
    assert shot_step_label(3, 8, "核心原理") == "生成分镜 3/8：核心原理"


def test_shot_step_label_appends_validation_retry() -> None:
    label = shot_step_label(4, 8, "核心原理", attempt=2, max_attempts=3)
    assert label == "生成分镜 4/8：核心原理 · 第 2/3 次校验重试"


def test_tts_step_label_shows_step_in_parentheses() -> None:
    """配音的步骤文案（设计 Part B §4）：配音 x/N：标题（补留白）。"""
    assert tts_step_label(3, 8, "产品亮相") == "配音 3/8：产品亮相"
    assert tts_step_label(3, 8, "产品亮相", "补留白") == "配音 3/8：产品亮相（补留白）"


def _job(**overrides) -> AiJob:
    values = dict(
        id="job-1",
        project_id="p-1",
        kind="storyboard",
        status="running",
        progress=0.5,
        current_step="生成分镜 3/8：核心原理",
        created_at=datetime(2026, 12, 26, 10, 0, 0, tzinfo=UTC),
        started_at=datetime(2026, 12, 26, 10, 0, 1, tzinfo=UTC),
        detail={
            "phase": "shots",
            "done": 4,
            "total": 8,
            "shots": [
                {"shot_id": "s1", "title": "开场", "status": "ok", "attempts": 1},
                {"shot_id": "s2", "title": "原理", "status": "running", "attempts": 2},
            ],
            "steps": [],
        },
    )
    values.update(overrides)
    return AiJob(**values)


def test_ai_job_out_expands_detail_into_contract() -> None:
    out = ai_job_out(_job(), now=datetime(2026, 12, 26, 10, 0, 31, tzinfo=UTC))

    assert out.id == "job-1"
    assert out.kind == "storyboard"
    assert out.status == "running"
    assert out.progress == 0.5
    assert out.done == 4 and out.total == 8
    assert out.phase == "shots"
    assert out.current_step == "生成分镜 3/8：核心原理"
    assert [shot.status for shot in out.shots] == ["ok", "running"]
    assert out.shots[1].attempts == 2
    assert out.shots_ok == 1  # 镜头级「已完成 k 镜」：只数 ok（契约对齐，分母 shots.length）
    assert out.steps == []
    assert out.target_shot_id is None
    assert out.result is None
    assert out.cancel_requested is False
    assert out.error_code is None
    assert out.elapsed_seconds == 30.0  # 按 started_at 即时计算，不落库
    assert out.created_at is not None and out.started_at is not None


def test_ai_job_out_freezes_elapsed_at_finish_and_flags_cancel() -> None:
    started = datetime(2026, 12, 26, 10, 0, 1, tzinfo=UTC)
    job = _job(
        status="cancelled",
        cancel_requested_at=started + timedelta(seconds=5),
        finished_at=started + timedelta(seconds=12),
    )
    out = ai_job_out(job, now=datetime(2026, 12, 26, 23, 0, 0, tzinfo=UTC))

    assert out.cancel_requested is True
    assert out.elapsed_seconds == 12.0  # 终态后耗时定格，不再随查询时间增长


def test_ai_job_out_reports_review_blocked_result() -> None:
    job = _job(
        status="failed",
        error_code="review_blocked",
        error="技术内容审核发现 1 个错误",
        result={"issues": [{"level": "error", "message": "「100%」…"}]},
    )
    out = ai_job_out(job)

    assert out.status == "failed"
    assert out.error_code == "review_blocked"
    assert out.result is not None and out.result["issues"][0]["level"] == "error"


def test_ai_job_out_exposes_tts_step() -> None:
    """配音任务的明细带一镜内部步骤（合成/探测/补留白/上传）；storyboard 条目没有 step。"""
    job = _job(
        kind="tts",
        detail={
            "phase": "tts",
            "done": 1,
            "total": 2,
            "shots": [
                {"shot_id": "s1", "title": "开场", "status": "ok", "step": "上传"},
                {"shot_id": "s2", "title": "原理", "status": "running", "step": "补留白"},
            ],
            "steps": [],
        },
    )
    out = ai_job_out(job)

    assert out.shots[0].step == "上传"
    assert out.shots[1].step == "补留白"
    # storyboard 明细没有 step 字段：契约上恒为空。
    assert ai_job_out(_job()).shots[0].step is None


def test_ai_job_out_without_started_at_reports_zero_elapsed() -> None:
    job = _job(status="pending", started_at=None)
    out = ai_job_out(job)

    assert out.status == "pending"
    assert out.elapsed_seconds == 0.0


# ---------------------------------------------------------------------------
# 取消与冲突原语（审查整改回归）
# ---------------------------------------------------------------------------


async def test_run_unit_refuses_to_start_after_cancel_request() -> None:
    """M1 回归：取消在「上一次落库提交」期间到达时 units 为空，request_cancel 遍历
    不到任何在途单元——run_unit 入口必须再查一次 cancel_event，否则下一个 LLM 单元
    （如 review）会照常启动并完整跑完。"""
    handle = ai_jobs_service._JobHandle()
    handle.cancel_event.set()
    ran = False

    async def unit() -> str:
        nonlocal ran
        ran = True
        return "ran"

    coro = unit()
    result = await handle.run_unit(coro)

    assert result is ai_jobs_service._CANCELLED
    assert ran is False
    assert coro.cr_await is None  # 协程已被关闭，不会挂起等着被回收警告


def test_only_the_active_unique_index_translates_to_conflict() -> None:
    """m5 回归：只有撞上 uq_ai_jobs_active 才翻译成 409；FK 等其他完整性错误不掩盖。"""

    def integrity(orig) -> IntegrityError:
        return IntegrityError("INSERT INTO ai_jobs ...", {}, orig)

    assert ai_jobs_service._is_active_index_violation(
        integrity(SimpleNamespace(diag=SimpleNamespace(constraint_name="uq_ai_jobs_active")))
    )
    assert ai_jobs_service._is_active_index_violation(
        integrity(Exception('duplicate key value violates unique constraint "uq_ai_jobs_active"'))
    )
    assert not ai_jobs_service._is_active_index_violation(
        integrity(SimpleNamespace(diag=SimpleNamespace(constraint_name="fk_ai_jobs_project_id")))
    )
    assert not ai_jobs_service._is_active_index_violation(
        integrity(Exception("foreign key violation"))
    )


def test_to_request_keeps_only_explicit_fields() -> None:
    """m7 回归：detail.request 只存显式给出的字段，缺省值不落库。"""
    assert AiJobCreate(kind="storyboard").to_request() == {}
    explicit = AiJobCreate(kind="storyboard", regenerate=True, confirm_review_errors=True)
    assert explicit.to_request() == {"regenerate": True, "confirm_review_errors": True}


# ---------------------------------------------------------------------------
# 关闭路径的优雅 / 硬取消（m6 固化；无 DB：会话工厂由 autouse 夹具替换为抛错，
# shutdown_jobs 对置终态失败本就宽容）
# ---------------------------------------------------------------------------


async def test_shutdown_requests_graceful_cancel_before_hard_cancel() -> None:
    """m6 优雅路径：shutdown 先 request_cancel——响应取消信号的调度协程正常收尾，
    不走硬取消（task 不带 cancelled 标记）。"""
    handle = ai_jobs_service._JobHandle()

    async def cooperates() -> None:
        await handle.cancel_event.wait()  # 优雅信号一到立刻收尾

    handle.task = asyncio.ensure_future(cooperates())
    ai_jobs_service._handles["job-ok"] = handle

    await asyncio.wait_for(ai_jobs_service.shutdown_jobs(), timeout=5)

    assert handle.task.done()
    assert not handle.task.cancelled()


async def test_shutdown_hard_cancels_after_grace(monkeypatch) -> None:
    """m6 硬取消路径：在途单元吞掉优雅取消（模拟不可中断调用）时，宽限超时后
    task.cancel() 收场，注册表清空。"""
    monkeypatch.setattr(ai_jobs_service, "_SHUTDOWN_GRACE_SECONDS", 0.05)
    released = asyncio.Event()

    async def stubborn() -> None:
        try:
            await asyncio.shield(released.wait())  # 吞掉单元级取消
        except asyncio.CancelledError:
            return  # 任务级硬取消才停得住

    handle = ai_jobs_service._JobHandle(task=asyncio.ensure_future(stubborn()))
    ai_jobs_service._handles["job-stubborn"] = handle

    await asyncio.wait_for(ai_jobs_service.shutdown_jobs(), timeout=5)

    assert handle.task.done()
    assert ai_jobs_service._handles == {}
