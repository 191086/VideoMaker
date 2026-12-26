"""AI 任务纯逻辑的单测：进度换算、步骤文案与契约展开（不依赖数据库）。"""

from datetime import UTC, datetime, timedelta

from app.models import AiJob
from app.services.ai_jobs import ai_job_out, progress_ratio, shot_step_label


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
