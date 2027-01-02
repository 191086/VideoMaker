"""AI 任务纯逻辑的单测：进度换算、步骤文案、契约展开与取消/冲突原语（不依赖数据库）。"""

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from sqlalchemy.exc import IntegrityError

from app.models import AiJob
from app.schemas.api import AiJobCreate
from app.services import ai_jobs as ai_jobs_service
from app.services.ai_jobs import (
    ai_job_out,
    progress_ratio,
    refine_backfill_payload,
    refine_result_payload,
    refine_step_label,
    refine_steps,
    resolve_max_rounds,
    shot_step_label,
)
from app.services.director import RefineResult, RefineRound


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


# ---------------------------------------------------------------------------
# ai_refine：步骤骨架、步骤文案、max_rounds 解析与 result 组装（纯逻辑）
# ---------------------------------------------------------------------------


def test_refine_steps_is_two_r_plus_one_fixed_order() -> None:
    steps = refine_steps(2)

    assert len(steps) == 5  # 初始评审 + 每轮修改、复评
    assert [item["step_kind"] for item in steps] == [
        "initial_review",
        "revise",
        "recheck",
        "revise",
        "recheck",
    ]
    assert [item["round"] for item in steps] == [0, 1, 1, 2, 2]
    assert all(item["status"] == "pending" for item in steps)


def test_refine_step_label_covers_three_kinds_and_retry() -> None:
    assert refine_step_label("initial_review", 0) == "AI 优化：初始评审"
    assert refine_step_label("revise", 1) == "AI 优化：第 1 轮修改"
    assert refine_step_label("recheck", 1) == "AI 优化：第 1 轮复评"
    # 设计 Part B §2 的示例文案：修改步带校验重试
    assert (
        refine_step_label("revise", 1, attempt=2, max_attempts=3)
        == "AI 优化：第 1 轮修改（第 2/3 次校验重试）"
    )


def test_resolve_max_rounds_clamps_to_contract_range() -> None:
    assert resolve_max_rounds({}, 2) == 2  # 缺省走系统设置（默认 2）
    assert resolve_max_rounds({"max_rounds": 3}, 2) == 3
    assert resolve_max_rounds({"max_rounds": 0}, 2) == 1  # 契约 1..4，出界钳回
    assert resolve_max_rounds({"max_rounds": 9}, 2) == 4
    assert resolve_max_rounds({"max_rounds": "abc"}, 2) == 2  # 历史数据里的垃圾值回缺省


def _refine_result() -> RefineResult:
    issue = {"severity": "major", "problem": "文字压在曲线上"}
    rounds = [
        RefineRound(
            index=1,
            score_before=60,
            issues=[issue],
            applied=True,
            note="已针对 1 个问题修改，复评 88 分",
        )
    ]
    return RefineResult(
        scene={"scene_id": "s1"},
        layout=None,
        changed=True,
        initial_score=60,
        final_score=88,
        verdict="更好",
        rounds=rounds,
        remaining_issues=[issue],
    )


def test_refine_result_payload_matches_refine_out_shape() -> None:
    shot = SimpleNamespace(
        id="s1",
        project_id="p1",
        order_index=0,
        title="梯度下降",
        narration="n",
        visual="v",
        key_message=None,
        transition=None,
        components=None,
        duration=8.0,
        scene={},
        layout=None,
        locked_elements=None,
        scene_version=2,
        dsl_status="ok",
        dsl_errors=None,
        has_audio=False,
        audio_duration=None,
        voice=None,
        voice_style=None,
        voice_rate=None,
        subtitles=None,
        narration_cues=None,
        updated_at=datetime(2026, 12, 31, tzinfo=UTC),
    )

    payload = refine_result_payload(_refine_result(), shot)  # type: ignore[arg-type]

    assert payload["changed"] is True
    assert (payload["initial_score"], payload["final_score"]) == (60, 88)
    assert payload["verdict"] == "更好"
    assert payload["rounds"][0]["index"] == 1 and payload["rounds"][0]["applied"] is True
    assert payload["remaining_issues"][0]["problem"] == "文字压在曲线上"
    assert payload["shot"]["id"] == "s1"
    assert payload["shot"]["scene_version"] == 2  # 补写终态靠它做可撤销并入


def test_refine_backfill_payload_keeps_full_refine_out_shape() -> None:
    snapshot = {
        "scene": {"scene_id": "s1"},
        "layout": None,
        "initial_score": 60,
        "score": 88,
        "verdict": "更好",
        "issues": [{"severity": "minor", "problem": "留白略多"}],
        # adopted 快照带的是 RefineRound 对象（由 _round_record / refine_round_out 各自序列化）
        "rounds": [RefineRound(index=1, score_before=60, issues=[], applied=True, note="n")],
    }
    shot = SimpleNamespace(
        id="s1",
        scene_version=3,
        project_id="p1",
        order_index=0,
        title="梯度下降",
        narration="n",
        visual="v",
        key_message=None,
        transition=None,
        components=None,
        duration=8.0,
        scene={},
        layout=None,
        locked_elements=None,
        dsl_status="ok",
        dsl_errors=None,
        has_audio=False,
        audio_duration=None,
        voice=None,
        voice_style=None,
        voice_rate=None,
        subtitles=None,
        narration_cues=None,
        updated_at=datetime(2026, 12, 31, tzinfo=UTC),
    )

    payload = refine_backfill_payload(snapshot, shot)  # type: ignore[arg-type]

    # 契约②：补写终态的 result 必须是完整 RefineOut（尤其 shot），changed 恒为 True
    assert payload["changed"] is True
    assert (payload["initial_score"], payload["final_score"]) == (60, 88)
    assert payload["rounds"] == [
        {"index": 1, "score_before": 60, "issues": [], "applied": True, "note": "n"}
    ]
    assert payload["remaining_issues"] == snapshot["issues"]
    assert payload["shot"]["id"] == "s1"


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
