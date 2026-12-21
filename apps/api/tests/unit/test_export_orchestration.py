"""导出任务并行编排（审查 M8）：独立 session 写进度、失败统一取消等待、进度公式。

不跑 Remotion（render_scene 换成假实现）、不碰数据库（session_factory 换成记录型假实现）。
"""

import threading
import time

import pytest

from app.workers.tasks.export import render_pending


class FakeRow:
    def __init__(self) -> None:
        self.current_step: str | None = None
        self.progress: float = 0.0


class FakeSession:
    sessions: list["FakeSession"] = []
    row = FakeRow()

    def __init__(self) -> None:
        type(self).sessions.append(self)

    async def __aenter__(self) -> "FakeSession":
        return self

    async def __aexit__(self, *args) -> bool:
        return False

    async def get(self, model, key):
        return type(self).row

    async def commit(self) -> None:
        return None


def _item(index: int) -> tuple:
    return (object(), {"index": index}, f"/tmp/segment-{index}.mp4")


@pytest.fixture(autouse=True)
def fake_render_scene(monkeypatch):
    from app.services import render as render_service

    monkeypatch.setattr(render_service, "render_scene", lambda props, segment: None)


async def test_progress_formula_and_independent_sessions() -> None:
    """进度 = 起点 + 完成数 × 刻度；每个任务用独立 session（不共用外层 AsyncSession）。"""
    FakeSession.sessions.clear()
    FakeSession.row.progress = 0.0
    pending = [_item(i) for i in range(4)]

    await render_pending(
        pending, job_id="job-1", parallel=2, base_progress=0.7, session_factory=FakeSession
    )

    assert FakeSession.row.progress == pytest.approx(0.95)  # 0.7 + 4 × (0.25/4)，钳在 0.95
    assert FakeSession.row.current_step == "渲染分镜 4/4 完成"
    assert len({id(s) for s in FakeSession.sessions}) == 4, "每个任务独立开 session，不共用一个"


async def test_render_concurrency_is_bounded(monkeypatch) -> None:
    """并行度受 parallel 限制：同时在跑的渲染不超过信号量额度。"""
    from app.services import render as render_service

    state = {"active": 0, "max_active": 0}
    lock = threading.Lock()

    def fake_render(props, segment):
        with lock:
            state["active"] += 1
            state["max_active"] = max(state["max_active"], state["active"])
        time.sleep(0.02)
        with lock:
            state["active"] -= 1

    monkeypatch.setattr(render_service, "render_scene", fake_render)
    await render_pending(
        [_item(i) for i in range(6)],
        job_id="job-2",
        parallel=2,
        base_progress=0.0,
        session_factory=FakeSession,
    )

    assert state["max_active"] == 2, f"并行度应为 2，实际 {state['max_active']}"


async def test_failure_cancels_and_awaits_remaining_tasks() -> None:
    """一项失败：已排队的任务不再渲染、未开始的任务被取消并等完，异常统一抛出。"""
    from app.services import render as render_service

    finished: list[int] = []

    def fake_render(props, segment):
        if props["index"] == 0:
            raise RuntimeError("remotion boom")
        finished.append(props["index"])

    render_service.render_scene = fake_render
    FakeSession.row.progress = 0.0
    FakeSession.sessions.clear()

    with pytest.raises(RuntimeError, match="remotion boom"):
        await render_pending(
            [_item(i) for i in range(4)],
            job_id="job-3",
            parallel=1,
            base_progress=0.0,
            session_factory=FakeSession,
        )

    assert finished == [], "失败后不应继续渲染其余片段"
    assert FakeSession.row.progress == 0.0, "失败的渲染不写进度"
