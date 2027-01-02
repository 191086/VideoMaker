"""AI 任务接口与调度循环的集成测试（走查 #3）。

接口语义用 ``paused_jobs`` 阻止调度协程（任务停在 pending，不真正执行）；调度循环
用可控假 LLM 真跑（scene 调用可停闸、可在第 N 镜后抛网络错误、review 可注入问题）。
测试与调度循环共用同一条测试连接：靠「闸门停住 / await 任务完成」保证同一时刻
只有一个会话在用连接。提示词质量与真实 LLM 由 scripts/acceptance.py 验收。
"""

import asyncio
from datetime import UTC, datetime

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AiJob, Project, SceneVersion
from app.services import ai_jobs as ai_jobs_service
from app.services.llm import LLMError
from app.services.llm.mock import MockLLMClient

REVIEW_ERROR = {
    "level": "error",
    "code": "unsupported_claim",
    "message": "「100%」是没有依据的性能结论",
    "shot_index": 0,
    "quote": "100%",
    "suggestion": "改为量级描述",
}


# ---------------------------------------------------------------------------
# 可控假 LLM 与运行夹具
# ---------------------------------------------------------------------------


class FakeLLM:
    """Mock 导演的闸门版：前 ``pass_through`` 次 scene 直接放行，之后的调用要么停闸
    （等待中可被取消）、要么抛网络错误；review 可注入问题清单。scene 产出委托
    Mock 导演，保证拿到合法 Scene DSL；invalid_scene_times 模拟校验失败触发修复。"""

    provider = "fake"

    def __init__(self) -> None:
        self._mock = MockLLMClient()
        self.review_issues: list[dict] | None = None
        self.hold_review = False  # review 停闸：未 set 的 review_gate 让审核调用停住（可被取消）
        self.review_gate = asyncio.Event()
        self.review_entered = asyncio.Event()
        self.scene_error: Exception | None = None
        self.invalid_scene_times = 0
        self.poison_scene_ends = 0  # 前 N 个 scene 响应带 end:"abc"（真实 LLM 会输出的非法值）
        self.pass_through = 10**9
        self.gate = asyncio.Event()  # 停闸点：未 set 时 scene 调用停在这里（可被取消打断）
        self.on_park = None  # 停闸点回调（在调度协程内串行执行，用自己的短会话）
        self.scene_calls = 0

    async def complete_json(self, *, task, system, payload, temperature=0.4, images=None):
        if task == "review":
            self.review_entered.set()
            if self.hold_review:
                await self.review_gate.wait()  # 默认停闸：等待期间可被取消打断
        if task == "review" and self.review_issues is not None:
            return {"issues": self.review_issues}
        if task == "scene":
            self.scene_calls += 1
            if self.scene_calls > self.pass_through:
                if self.on_park is not None:
                    await self.on_park()
                if self.scene_error is not None:
                    raise self.scene_error
                await self.gate.wait()  # 默认停闸：等待期间可被取消打断
            if self.invalid_scene_times > 0:
                self.invalid_scene_times -= 1
                return {}  # 缺 elements：校验失败，导演走修复重试
        result = await self._mock.complete_json(
            task=task, system=system, payload=payload, temperature=temperature, images=images
        )
        if task == "scene" and self.poison_scene_ends > 0:
            self.poison_scene_ends -= 1
            scene = dict(result)
            animations = [dict(item) for item in scene.get("animations") or []]
            if animations:
                animations[0]["end"] = "abc"
                scene["animations"] = animations
            return scene
        return result


@pytest.fixture
def fake_llm(monkeypatch) -> FakeLLM:
    llm = FakeLLM()
    monkeypatch.setattr(ai_jobs_service, "get_llm", lambda: llm)
    return llm


class RefineFakeLLM(FakeLLM):
    """ai_refine 的可控假 LLM：critique 按脚本出分（可停闸 / 可在 N 次后抛网络错误），
    edit 默认走 Mock 导演（可停闸 / 可抛错 / 可输出不合法场景）。停闸回调（on_*_park）
    跑在调度协程内，测试用它从任务内部触发取消等操作。"""

    def __init__(self) -> None:
        super().__init__()
        self.critiques: list[dict] = []  # 按次出分；耗尽后走 Mock（首轮 64、之后 91）
        self.invalid_edits = 0  # 前 N 次 edit 输出不合法场景（触发校验修复重试）
        self.hold_critique_after = 10**9  # 第 N 次 critique 之后停闸（等待中可被取消）
        self.critique_error_after = 10**9  # 第 N 次 critique 之后抛网络错误
        self.critique_error: Exception | None = None
        self.on_critique_park = None
        self.critique_calls = 0
        self.edit_calls = 0

    async def complete_json(self, *, task, system, payload, temperature=0.4, images=None):
        if task == "critique":
            self.critique_calls += 1
            if self.critique_calls > self.critique_error_after:
                raise (
                    self.critique_error
                    if self.critique_error is not None
                    else LLMError("评审连接被重置")
                )
            if self.critique_calls > self.hold_critique_after:
                if self.on_critique_park is not None:
                    await self.on_critique_park()
                await self.gate.wait()  # 停闸：等待期间可被取消打断
            if self.critiques:
                return self.critiques.pop(0)
        if task == "edit":
            self.edit_calls += 1
            if self.invalid_edits > 0:
                self.invalid_edits -= 1
                return {}  # 缺 elements：修改过不了校验，走修复重试
        return await self._mock.complete_json(
            task=task, system=system, payload=payload, temperature=temperature, images=images
        )


@pytest.fixture
def refine_llm(monkeypatch) -> RefineFakeLLM:
    llm = RefineFakeLLM()
    monkeypatch.setattr(ai_jobs_service, "get_llm", lambda: llm)
    return llm


@pytest.fixture
def fake_still_renderer(monkeypatch):
    """评审静帧不真跑 Remotion CLI（回路与落库仍走真实代码）。真实渲染由人工验收覆盖。"""
    from pathlib import Path

    from app.services import render as render_service

    def fake_render_still(props: dict, out_path: Path, frame: int) -> None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(b"png")

    monkeypatch.setattr(render_service, "render_still", fake_render_still)


@pytest.fixture
def job_runner(db_connection, monkeypatch) -> None:
    """调度循环的会话绑定到测试事务所在的连接。调度循环在每次等待（LLM 在途）之前
    都以 commit 收尾，不占用打开的事务，因此与测试会话在一条连接上不会交错保存点；
    测试侧仍遵守「await 任务完成期间不做自己的查询」。需要在镜头边界内介入的测试
    用 on_park 回调（跑在调度协程内，用自己的短会话，与两边都串行）。"""

    def factory():
        return AsyncSession(
            bind=db_connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
        )

    monkeypatch.setattr(ai_jobs_service, "_open_session", factory)


@pytest.fixture
def paused_jobs(monkeypatch) -> None:
    """POST /ai-jobs 正常建任务并返回 202，但不启动调度协程（任务停在 pending）。"""
    monkeypatch.setattr(ai_jobs_service, "_spawn", lambda job_id: None)


async def _scripted_project(client: AsyncClient, project: dict) -> dict:
    """生成脚本（Mock 导演 6 个分镜），场景尚未生成。"""
    response = await client.post(f"/api/projects/{project['id']}/script")
    assert response.status_code == 200, response.text
    return response.json()


async def _start_job(client: AsyncClient, project_id: str, **payload) -> dict:
    response = await client.post(
        f"/api/projects/{project_id}/ai-jobs", json={"kind": "storyboard", **payload}
    )
    assert response.status_code == 202, response.text
    return response.json()


async def _latest(client: AsyncClient, project_id: str) -> dict:
    response = await client.get(f"/api/projects/{project_id}/ai-jobs/latest")
    assert response.status_code == 200, response.text
    return response.json()


async def _job_by_id(client: AsyncClient, job_id: str) -> dict:
    """按 id 取任务：测试夹具把整个测试放进一个事务，同一事务里的 now() 相同，
    多条任务 created_at 打平，latest 的排序不稳定；生产里每次发起是独立事务，无此问题。"""
    response = await client.get(f"/api/ai-jobs/{job_id}")
    assert response.status_code == 200, response.text
    return response.json()


async def _await_job(job_id: str) -> None:
    """等调度协程退出（此刻测试不占用连接，调度循环独占它）。"""
    handle = ai_jobs_service._handles.get(job_id)
    assert handle is not None and handle.task is not None, "任务句柄已被清理或未启动"
    await asyncio.wait_for(handle.task, timeout=15)


# ---------------------------------------------------------------------------
# 接口语义：发起 / 重复发起 / 轮询 / 恢复 / 取消
# ---------------------------------------------------------------------------


async def test_create_job_returns_202_with_contract_shape(
    client: AsyncClient, project: dict, paused_jobs: None
) -> None:
    await _scripted_project(client, project)

    body = await _start_job(client, project["id"])

    assert body["kind"] == "storyboard"
    assert body["project_id"] == project["id"]
    assert body["status"] == "pending"
    assert body["progress"] == 0.0
    assert body["done"] == 0 and body["total"] == 0
    assert body["shots_ok"] == 0
    assert body["shots"] == [] and body["steps"] == []
    assert body["phase"] is None and body["current_step"] is None
    assert body["target_shot_id"] is None and body["result"] is None
    assert body["cancel_requested"] is False
    assert body["error_code"] is None and body["error"] is None
    assert body["elapsed_seconds"] == 0.0
    assert body["started_at"] is None and body["finished_at"] is None
    assert body["created_at"] is not None


async def test_duplicate_job_returns_409_with_running_job(
    client: AsyncClient, project: dict, paused_jobs: None
) -> None:
    await _scripted_project(client, project)
    first = await _start_job(client, project["id"])

    response = await client.post(
        f"/api/projects/{project['id']}/ai-jobs", json={"kind": "storyboard"}
    )

    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["code"] == "job_already_running"
    assert detail["job_id"] == first["id"]
    assert detail["kind"] == "storyboard"
    assert detail["message"] == "已有任务进行中，可取消后再试"


async def test_unimplemented_kinds_are_rejected_for_now(
    client: AsyncClient, project: dict, paused_jobs: None
) -> None:
    await _scripted_project(client, project)

    missing = await client.post(
        f"/api/projects/{project['id']}/ai-jobs", json={"kind": "ai_refine"}
    )
    assert missing.status_code == 422  # ai_refine 必须带 shot_id

    response = await client.post(
        f"/api/projects/{project['id']}/ai-jobs", json={"kind": "tts", "shot_id": "s"}
    )
    assert response.status_code == 400, response.text  # tts runner 在后续 PR 接入
    assert "暂未支持" in response.json()["detail"]

    bogus = await client.post(f"/api/projects/{project['id']}/ai-jobs", json={"kind": "nope"})
    assert bogus.status_code == 422


async def test_start_job_requires_a_script(
    client: AsyncClient, project: dict, paused_jobs: None
) -> None:
    response = await client.post(
        f"/api/projects/{project['id']}/ai-jobs", json={"kind": "storyboard"}
    )

    assert response.status_code == 400
    assert "先生成脚本" in response.json()["detail"]


async def test_latest_job_returns_204_when_never_started(
    client: AsyncClient, project: dict
) -> None:
    response = await client.get(f"/api/projects/{project['id']}/ai-jobs/latest")

    assert response.status_code == 204


async def test_latest_job_returns_most_recent_one(
    client: AsyncClient, project: dict, paused_jobs: None
) -> None:
    other = (await client.post("/api/projects", json={"name": "别的项目", "topic": "t"})).json()
    await _scripted_project(client, project)
    first = await _start_job(client, project["id"])

    body = await _latest(client, project["id"])
    assert body["id"] == first["id"]

    # 项目隔离：其他项目查不到这条任务
    assert (await client.get(f"/api/projects/{other['id']}/ai-jobs/latest")).status_code == 204
    assert (await client.get("/api/projects/missing/ai-jobs/latest")).status_code == 404


async def test_cancel_pending_job_is_immediate_and_idempotent(
    client: AsyncClient, project: dict, paused_jobs: None
) -> None:
    await _scripted_project(client, project)
    job = await _start_job(client, project["id"])

    first = await client.post(f"/api/ai-jobs/{job['id']}/cancel")
    assert first.status_code == 200
    body = first.json()
    assert body["status"] == "cancelled"
    assert body["cancel_requested"] is True
    assert body["finished_at"] is not None

    # 幂等：再取消一次原样返回，不报错
    second = await client.post(f"/api/ai-jobs/{job['id']}/cancel")
    assert second.status_code == 200
    assert second.json()["status"] == "cancelled"

    assert (await client.post("/api/ai-jobs/missing/cancel")).status_code == 404


async def test_cancel_finished_job_returns_it_as_is(
    client: AsyncClient, db: AsyncSession, project: dict
) -> None:
    job = AiJob(project_id=project["id"], kind="storyboard", status="succeeded", progress=1.0)
    db.add(job)
    await db.flush()

    response = await client.post(f"/api/ai-jobs/{job.id}/cancel")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "succeeded"
    assert body["cancel_requested"] is False


# ---------------------------------------------------------------------------
# 守卫：项目有进行中任务时，写分镜数据的路由 409 project_job_running
# ---------------------------------------------------------------------------


async def test_guards_block_writes_while_job_running(
    client: AsyncClient, db: AsyncSession, project: dict
) -> None:
    detail = await _scripted_project(client, project)
    shot_id = detail["shots"][0]["id"]
    job = AiJob(project_id=project["id"], kind="storyboard", status="running")
    db.add(job)
    await db.flush()

    protected = [
        ("patch", f"/api/shots/{shot_id}", {"title": "改名"}),
        ("post", f"/api/shots/{shot_id}/regenerate", None),
        ("post", f"/api/shots/{shot_id}/tts", None),
        ("post", f"/api/shots/{shot_id}/ai-refine", None),
        ("post", f"/api/projects/{project['id']}/storyboard", None),
        ("post", f"/api/projects/{project['id']}/export", None),
        ("post", f"/api/projects/{project['id']}/shots/merge", {"shot_ids": [shot_id]}),
        ("post", f"/api/projects/{project['id']}/shots", {"title": "新镜"}),
        ("delete", f"/api/projects/{project['id']}", None),
    ]
    for method, url, payload in protected:
        response = await client.request(method, url, json=payload)
        assert response.status_code == 409, f"{method} {url}: {response.text}"
        payload_ = response.json()["detail"]
        assert payload_["code"] == "project_job_running"
        assert payload_["job_id"] == job.id
        assert payload_["kind"] == "storyboard"
        assert payload_["message"] == "任务进行中，暂不能修改分镜"

    # 守卫只认 AI 任务；写项目级字段、只读与渲染接口不受影响。
    unaffected = [
        ("patch", f"/api/projects/{project['id']}", {"name": "改名"}),
        ("post", f"/api/projects/{project['id']}/plan", {"section": "hook"}),
        ("get", f"/api/shots/{shot_id}/versions", None),
        ("get", f"/api/projects/{project['id']}/export-checks", None),
    ]
    for method, url, payload in unaffected:
        response = await client.request(method, url, json=payload)
        assert response.status_code == 200, f"{method} {url}: {response.text}"


async def test_guard_blocks_asset_delete_while_job_running(
    client: AsyncClient, db: AsyncSession, project: dict
) -> None:
    """删除素材可能让未生成镜头的引用悬空：任务进行中时禁止（守卫矩阵）。"""
    import io

    from tests.conftest import fake_upload_bytes

    upload = await client.post(
        f"/api/projects/{project['id']}/assets",
        files={"file": ("a.png", io.BytesIO(fake_upload_bytes("a.png")), "image/png")},
    )
    assert upload.status_code == 201, upload.text
    asset_id = upload.json()["id"]

    job = AiJob(project_id=project["id"], kind="storyboard", status="running")
    db.add(job)
    await db.flush()

    response = await client.delete(f"/api/assets/{asset_id}")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "project_job_running"

    # 上传不受影响（守卫矩阵：素材上传放开）。
    another = await client.post(
        f"/api/projects/{project['id']}/assets",
        files={"file": ("b.png", io.BytesIO(fake_upload_bytes("b.png")), "image/png")},
    )
    assert another.status_code == 201


# ---------------------------------------------------------------------------
# 调度循环：review → shots → finalize
# ---------------------------------------------------------------------------


async def test_storyboard_job_runs_to_success(
    client: AsyncClient, db: AsyncSession, project: dict, job_runner: None, fake_llm: FakeLLM
) -> None:
    await _scripted_project(client, project)
    job = await _start_job(client, project["id"])
    await _await_job(job["id"])

    body = await _latest(client, project["id"])
    assert body["status"] == "succeeded"
    assert body["phase"] == "finalize"
    assert (body["done"], body["total"]) == (7, 7)  # 6 镜 + 1 次审核
    assert body["progress"] == 1.0
    assert body["error_code"] is None and body["error"] is None
    assert body["cancel_requested"] is False
    assert [shot["status"] for shot in body["shots"]] == ["ok"] * 6
    assert body["shots_ok"] == 6
    assert all(shot["attempts"] == 1 for shot in body["shots"])
    assert body["elapsed_seconds"] >= 0

    detail = (await client.get(f"/api/projects/{project['id']}")).json()
    assert detail["status"] == "storyboarded"
    assert all(shot["dsl_status"] == "ok" and shot["scene"] for shot in detail["shots"])
    # 逐镜落库：每镜各有一条 AI 场景版本，可逐镜回滚
    versions = await db.scalar(select(func.count()).select_from(SceneVersion))
    assert versions == 6


async def test_job_with_no_pending_shots_succeeds_immediately(
    client: AsyncClient, storyboarded_project: dict, job_runner: None, fake_llm: FakeLLM
) -> None:
    project_id = storyboarded_project["id"]
    job = await _start_job(client, project_id)
    await _await_job(job["id"])

    body = await _latest(client, project_id)
    assert body["status"] == "succeeded"
    assert (body["done"], body["total"]) == (0, 0)
    assert body["progress"] == 1.0
    assert body["shots"] == []


async def test_review_blocked_blocks_and_confirm_resubmit_succeeds(
    client: AsyncClient, project: dict, job_runner: None, fake_llm: FakeLLM
) -> None:
    await _scripted_project(client, project)
    fake_llm.review_issues = [REVIEW_ERROR]

    job = await _start_job(client, project["id"])
    await _await_job(job["id"])

    body = await _latest(client, project["id"])
    assert body["status"] == "failed"
    assert body["error_code"] == "review_blocked"
    assert body["error"] and "审核" in body["error"]
    assert body["result"]["issues"][0]["code"] == "unsupported_claim"
    assert body["done"] == 0 and body["total"] == 7
    assert body["shots_ok"] == 0
    # P3-3：失败路径明细与终态一致，不留 6×pending 与步骤文案残影。
    assert [shot["status"] for shot in body["shots"]] == ["skipped"] * 6
    assert body["current_step"] is None
    detail = (await client.get(f"/api/projects/{project['id']}")).json()
    assert all(shot["dsl_status"] == "none" for shot in detail["shots"])

    # 任务已终态：可以重新发起。确认忽略后审核放行（审核同样重跑一遍）。
    fake_llm.review_issues = None
    second = await _start_job(client, project["id"], confirm_review_errors=True)
    await _await_job(second["id"])

    body = await _job_by_id(client, second["id"])
    assert body["status"] == "succeeded"
    assert body["error_code"] is None


async def test_cancel_midway_interrupts_llm_and_keeps_completed_shots(
    client: AsyncClient, db: AsyncSession, project: dict, job_runner: None, fake_llm: FakeLLM
) -> None:
    await _scripted_project(client, project)
    fake_llm.pass_through = 1  # 第 1 镜直接放行，第 2 镜停闸
    job_ref: dict[str, str] = {}
    cancel_done = asyncio.Event()

    async def cancel_from_within() -> None:
        """在第 2 镜的 LLM 在途时取消（等价 cancel 接口的库内步骤 + 句柄通知）。
        取消立刻打断在途单元：回调返回后 fake 的停闸等待直接收到取消。"""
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
        cancel_done.set()

    fake_llm.on_park = cancel_from_within
    job = await _start_job(client, project["id"])
    job_ref["id"] = job["id"]
    await _await_job(job["id"])
    assert cancel_done.is_set()

    body = await _job_by_id(client, job["id"])
    assert body["status"] == "cancelled"
    assert [shot["status"] for shot in body["shots"]] == [
        "ok",
        "cancelled",
        "cancelled",
        "cancelled",
        "cancelled",
        "cancelled",
    ]
    assert body["done"] == 2  # 审核 + 已落库的第 1 镜
    assert body["shots_ok"] == 1

    detail = (await client.get(f"/api/projects/{project['id']}")).json()
    first, *rest = detail["shots"]
    assert first["dsl_status"] == "ok" and first["scene"]
    assert all(shot["scene"] is None for shot in rest)
    kept = await db.scalar(
        select(func.count()).select_from(SceneVersion).where(SceneVersion.shot_id == first["id"])
    )
    assert kept == 1

    # 取消相当于暂停：再发起一次（全部放行）重过审核、只补剩余 5 镜
    fake_llm.on_park = None
    fake_llm.pass_through = 10**9
    resumed = await _start_job(client, project["id"])
    await _await_job(resumed["id"])
    body = await _job_by_id(client, resumed["id"])
    assert body["status"] == "succeeded"
    assert (body["done"], body["total"]) == (6, 6)  # 审核 1 次 + 补 5 镜
    assert body["shots_ok"] == 5
    assert [shot["status"] for shot in body["shots"]] == ["ok"] * 5

    detail = (await client.get(f"/api/projects/{project['id']}")).json()
    assert detail["status"] == "storyboarded"
    assert all(shot["dsl_status"] == "ok" for shot in detail["shots"])


async def test_llm_error_aborts_job_and_keeps_persisted_shots(
    client: AsyncClient, project: dict, job_runner: None, fake_llm: FakeLLM
) -> None:
    await _scripted_project(client, project)
    fake_llm.pass_through = 1
    fake_llm.scene_error = LLMError("连接被重置")

    job = await _start_job(client, project["id"])
    await _await_job(job["id"])

    body = await _latest(client, project["id"])
    assert body["status"] == "failed"
    assert body["error_code"] == "llm_error"
    assert "连接被重置" in body["error"]
    assert body["shots_ok"] == 1
    assert [shot["status"] for shot in body["shots"]] == [
        "ok",
        "error",
        "skipped",
        "skipped",
        "skipped",
        "skipped",
    ]

    detail = (await client.get(f"/api/projects/{project['id']}")).json()
    assert detail["shots"][0]["dsl_status"] == "ok"
    assert all(shot["scene"] is None for shot in detail["shots"][1:])


async def test_validation_retry_is_reflected_in_attempts(
    client: AsyncClient, project: dict, job_runner: None, fake_llm: FakeLLM
) -> None:
    await _scripted_project(client, project)
    fake_llm.invalid_scene_times = 1  # 第一次输出过不了校验，修复重试后通过

    job = await _start_job(client, project["id"])
    await _await_job(job["id"])

    body = await _latest(client, project["id"])
    assert body["status"] == "succeeded"
    assert body["shots"][0]["attempts"] == 2
    assert all(shot["attempts"] == 1 for shot in body["shots"][1:])


# ---------------------------------------------------------------------------
# 启动扫描：进程残留的进行中任务置终态
# ---------------------------------------------------------------------------


async def test_startup_scan_marks_stale_jobs(db: AsyncSession) -> None:
    first = Project(name="甲", topic="甲")
    second = Project(name="乙", topic="乙")
    db.add_all([first, second])
    await db.flush()
    running = AiJob(
        project_id=first.id,
        kind="storyboard",
        status="running",
        current_step="生成分镜 2/3：原理",
        detail={
            "phase": "shots",
            "done": 1,
            "total": 3,
            "shots": [
                {"shot_id": "s1", "title": "a", "status": "ok", "attempts": 1},
                {"shot_id": "s2", "title": "b", "status": "running", "attempts": 0},
                {"shot_id": "s3", "title": "c", "status": "pending", "attempts": 0},
            ],
        },
    )
    cancelling = AiJob(
        project_id=second.id,
        kind="storyboard",
        status="running",
        cancel_requested_at=datetime.now(UTC),
        detail={
            "phase": "shots",
            "done": 0,
            "total": 2,
            "shots": [
                {"shot_id": "s4", "title": "d", "status": "running", "attempts": 0},
                {"shot_id": "s5", "title": "e", "status": "pending", "attempts": 0},
            ],
        },
    )
    db.add_all([running, cancelling])
    await db.flush()

    count = await ai_jobs_service.interrupt_stale_jobs(db)

    assert count == 2
    await db.refresh(running)
    await db.refresh(cancelling)
    assert running.status == "failed"
    assert running.error_code == "interrupted"
    assert running.finished_at is not None
    assert running.current_step is None  # 残留的步骤文案清掉，不留「审核中」残影
    assert cancelling.status == "cancelled"
    assert cancelling.error_code is None
    # 明细与终态一致：已落库的镜保持 ok，其余按中断类型标 skipped / cancelled（m3）。
    assert [shot["status"] for shot in running.detail["shots"]] == ["ok", "skipped", "skipped"]
    assert [shot["status"] for shot in cancelling.detail["shots"]] == ["cancelled", "cancelled"]
    # 置完终态后部分唯一索引释放：同一项目可以重新发起（无 active 冲突）。
    assert await ai_jobs_service.find_active_job(db, first.id) is None


async def test_startup_scan_settles_refine_steps_and_clears_current_step(db: AsyncSession) -> None:
    """复审遗留：中断扫描对 steps 明细同样收尾（running → skipped/cancelled），
    并清 current_step；补写候选在内存里已随进程丢失，result 保持空。"""
    project = Project(name="丙", topic="丙")
    db.add(project)
    await db.flush()
    refining = AiJob(
        project_id=project.id,
        kind="ai_refine",
        status="running",
        target_shot_id="shot-1",
        current_step="AI 优化：第 1 轮修改（第 2/3 次校验重试）",
        detail={
            "phase": "refine",
            "done": 2,
            "total": 5,
            "steps": [
                {"step_kind": "initial_review", "round": 0, "status": "ok", "score": 60},
                {"step_kind": "revise", "round": 1, "status": "ok", "attempts": 1},
                {"step_kind": "recheck", "round": 1, "status": "running", "attempts": 0},
                {"step_kind": "revise", "round": 2, "status": "pending"},
                {"step_kind": "recheck", "round": 2, "status": "pending"},
            ],
        },
    )
    db.add(refining)
    await db.flush()

    count = await ai_jobs_service.interrupt_stale_jobs(db)

    assert count == 1
    await db.refresh(refining)
    assert refining.status == "failed"
    assert refining.error_code == "interrupted"
    assert refining.current_step is None
    assert refining.result is None
    statuses = [item["status"] for item in refining.detail["steps"]]
    assert statuses == ["ok", "ok", "skipped", "skipped", "skipped"]
    assert refining.detail["steps"][0]["score"] == 60  # 已完成步骤的明细原样保留


# ---------------------------------------------------------------------------
# 审查整改回归（PR #8 复审）
# ---------------------------------------------------------------------------


async def test_cancel_during_review_interrupts_review_unit(
    client: AsyncClient, project: dict, job_runner: None, fake_llm: FakeLLM
) -> None:
    """审核 LLM 在途时取消：审核单元立刻中断，镜头全部标 cancelled，无场景落库。"""
    await _scripted_project(client, project)
    fake_llm.hold_review = True
    job = await _start_job(client, project["id"])
    await asyncio.wait_for(fake_llm.review_entered.wait(), timeout=5)

    cancelled = await client.post(f"/api/ai-jobs/{job['id']}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["cancel_requested"] is True
    await _await_job(job["id"])

    body = await _job_by_id(client, job["id"])
    assert body["status"] == "cancelled"
    assert [shot["status"] for shot in body["shots"]] == ["cancelled"] * 6
    assert body["done"] == 0
    detail = (await client.get(f"/api/projects/{project['id']}")).json()
    assert all(shot["scene"] is None for shot in detail["shots"])


async def test_invalid_animation_end_repairs_then_shot_errors(
    client: AsyncClient, project: dict, job_runner: None, fake_llm: FakeLLM
) -> None:
    """M3 回归：真实 LLM 会输出非法 end（如 "5s"/null）。规范化不再抛异常——非法值
    进校验修复链，重试耗尽后该镜标 error（保留旧场景口径），其余镜头照常，任务按
    「跑完但有遗留」成功，没有孤儿 worker。"""
    await _scripted_project(client, project)
    fake_llm.poison_scene_ends = 3  # 第 1 镜的 3 次尝试全部带 end:"abc"

    job = await _start_job(client, project["id"])
    await _await_job(job["id"])

    body = await _job_by_id(client, job["id"])
    assert body["status"] == "succeeded"
    assert body["shots"][0]["status"] == "error"
    assert body["shots"][0]["attempts"] == 3
    assert body["shots_ok"] == 5
    assert [shot["status"] for shot in body["shots"][1:]] == ["ok"] * 5
    detail = (await client.get(f"/api/projects/{project['id']}")).json()
    first, *rest = detail["shots"]
    assert first["dsl_status"] == "error" and first["scene"] is None
    assert all(shot["dsl_status"] == "ok" for shot in rest)
    assert detail["status"] != "storyboarded"  # 有未通过镜头，不置 storyboarded


async def test_scheduler_crash_marks_job_failed_and_drains_workers(
    client: AsyncClient, project: dict, job_runner: None, fake_llm: FakeLLM, monkeypatch
) -> None:
    """调度循环自身异常（M3 防线）：排空在途 worker（不留孤儿协程），任务按
    internal_error 置失败而不是 error_code=NULL 的泛化失败。"""
    await _scripted_project(client, project)

    async def boom(db, shot, result, **kwargs):
        raise RuntimeError("落库失败")

    monkeypatch.setattr(ai_jobs_service.projects_service, "_store_generated_scene", boom)
    job = await _start_job(client, project["id"])
    await _await_job(job["id"])

    body = await _job_by_id(client, job["id"])
    assert body["status"] == "failed"
    assert body["error_code"] == "internal_error"
    assert "内部异常" in body["error"]
    # P3-3：明细与终态一致——没有 pending/running 残影，current_step 已清。
    assert all(shot["status"] in ("ok", "error", "skipped") for shot in body["shots"])
    assert body["current_step"] is None


class _SessionWithBrokenGet:
    """首查即抛瞬时 DB 错误的会话代理：模拟 claim 之前的数据库故障（M2 回归）。"""

    def __init__(self, real) -> None:
        self._real = real

    def __getattr__(self, name):
        return getattr(self._real, name)

    async def get(self, *args, **kwargs):
        raise OperationalError("SELECT ai_jobs ...", {}, RuntimeError("db down"))

    async def __aenter__(self):
        await self._real.__aenter__()
        return self

    async def __aexit__(self, *exc_info):
        return await self._real.__aexit__(*exc_info)


async def test_transient_failure_before_claim_marks_pending_job_failed(
    client: AsyncClient, db_connection, project: dict, monkeypatch
) -> None:
    """M2 回归：claim 前的瞬时异常也要把 pending 任务置终态——否则它永远占着部分
    唯一索引，项目无法再发起任何任务（409），且 error_code 不得是 NULL。"""
    await _scripted_project(client, project)
    calls = {"n": 0}

    def factory():
        calls["n"] += 1
        session = AsyncSession(
            bind=db_connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
        )
        if calls["n"] == 1:
            return _SessionWithBrokenGet(session)
        return session

    monkeypatch.setattr(ai_jobs_service, "_open_session", factory)
    job = await _start_job(client, project["id"])
    await _await_job(job["id"])

    body = await _job_by_id(client, job["id"])
    assert body["status"] == "failed"
    assert body["error_code"] == "internal_error"
    assert "内部异常" in body["error"]

    # 终态已置：部分唯一索引释放，项目可以再次发起（不再 409 job_already_running）。
    resumed = await client.post(
        f"/api/projects/{project['id']}/ai-jobs", json={"kind": "storyboard"}
    )
    assert resumed.status_code == 202


async def test_run_job_uses_handle_passed_by_spawn_not_registry(
    client: AsyncClient, db: AsyncSession, project: dict, job_runner: None, fake_llm: FakeLLM
) -> None:
    """P2 回归（shutdown 句柄竞态）：shutdown_jobs 先清注册表再发优雅取消，尚未首次
    执行的调度协程必须用 _spawn 显式传入的句柄（cancel_event 已置位），而不是回查
    注册表拿到全新句柄导致优雅取消信号丢失——旧实现下审核会照常停闸直到硬取消。"""
    await _scripted_project(client, project)
    fake_llm.hold_review = True
    job = AiJob(
        project_id=project["id"], kind="storyboard", status="pending", detail={"request": {}}
    )
    db.add(job)
    await db.flush()

    handle = ai_jobs_service._JobHandle()
    handle.cancel_event.set()  # 模拟 shutdown 已在旧句柄上发出优雅取消（注册表已清空）
    await asyncio.wait_for(ai_jobs_service._run_job(job.id, handle), timeout=10)

    await db.refresh(job)
    assert job.status == "cancelled"
    assert fake_llm.review_entered.is_set() is False  # 审核 LLM 单元根本没启动


async def test_latest_job_tie_breaks_deterministically(
    client: AsyncClient, db: AsyncSession, project: dict, paused_jobs: None
) -> None:
    """m4 固化：created_at 打平（测试夹具同一事务里 now() 相同）时按 id 次级排序，
    latest 结果稳定，不随实现细节漂移。"""
    await _scripted_project(client, project)
    first = AiJob(project_id=project["id"], kind="storyboard", status="succeeded")
    second = AiJob(project_id=project["id"], kind="storyboard", status="cancelled")
    db.add_all([first, second])
    await db.flush()

    latest = await ai_jobs_service.get_latest_job(db, project["id"])

    assert latest is not None
    assert latest.id == max(first.id, second.id)  # id desc 的稳定 tie-breaker


async def test_latest_endpoint_declares_204_in_openapi(client: AsyncClient) -> None:
    """m10 固化：latest 的 204 语义在 OpenAPI 里可见，前端与文档不再靠猜。"""
    spec = (await client.get("/openapi.json")).json()

    responses = spec["paths"]["/api/projects/{project_id}/ai-jobs/latest"]["get"]["responses"]
    assert "204" in responses


# ---------------------------------------------------------------------------
# ai_refine runner（后端二）：单镜优化任务
# ---------------------------------------------------------------------------


async def _start_refine_job(client: AsyncClient, project_id: str, shot_id: str, **payload) -> dict:
    response = await client.post(
        f"/api/projects/{project_id}/ai-jobs",
        json={"kind": "ai_refine", "shot_id": shot_id, **payload},
    )
    assert response.status_code == 202, response.text
    return response.json()


async def _cancel_from_db(job_id: str) -> None:
    """库内登记取消请求（等价 cancel 接口的前半步；句柄通知由调用方做）。"""
    from sqlalchemy import func, update

    async with ai_jobs_service._open_session() as session:
        await session.execute(
            update(AiJob)
            .where(AiJob.id == job_id, AiJob.status.in_(ai_jobs_service.ACTIVE_STATUSES))
            .values(cancel_requested_at=func.now())
        )
        await session.commit()


async def test_start_refine_job_validations(
    client: AsyncClient, project: dict, storyboarded_project: dict, paused_jobs: None
) -> None:
    project_id = storyboarded_project["id"]
    shot_id = storyboarded_project["shots"][0]["id"]

    # max_rounds 契约 ④：1..4，出界 422（缺省 2 由 runner 侧解析）
    for bad_rounds in (0, 5):
        response = await client.post(
            f"/api/projects/{project_id}/ai-jobs",
            json={"kind": "ai_refine", "shot_id": shot_id, "max_rounds": bad_rounds},
        )
        assert response.status_code == 422, response.text

    # 目标分镜必须属于本项目且已有场景
    scripted = await _scripted_project(client, project)
    no_scene = scripted["shots"][0]["id"]
    response = await client.post(
        f"/api/projects/{project['id']}/ai-jobs",
        json={"kind": "ai_refine", "shot_id": no_scene},
    )
    assert response.status_code == 400
    assert "还没有场景" in response.json()["detail"]

    response = await client.post(
        f"/api/projects/{project_id}/ai-jobs",
        json={"kind": "ai_refine", "shot_id": "missing-shot"},
    )
    assert response.status_code == 404


async def test_refine_job_runs_to_success_and_records_version(
    client: AsyncClient,
    db: AsyncSession,
    storyboarded_project: dict,
    job_runner: None,
    refine_llm: RefineFakeLLM,
    fake_still_renderer: None,
) -> None:
    project_id = storyboarded_project["id"]
    shot = storyboarded_project["shots"][2]

    job = await _start_refine_job(client, storyboarded_project["id"], shot["id"])
    assert job["target_shot_id"] == shot["id"]
    await _await_job(job["id"])

    body = await _job_by_id(client, job["id"])
    assert body["status"] == "succeeded"
    assert body["phase"] == "finalize"
    assert (body["done"], body["total"]) == (5, 5)  # max_rounds 缺省 2 → 2R+1 = 5 步
    assert body["progress"] == 1.0
    assert body["error_code"] is None and body["current_step"] is None

    # Mock 评审：首评 64 分带问题，修改后复评 91 分达标 → 第 2 轮整体跳过
    steps = body["steps"]
    assert len(steps) == 5
    assert [item["step_kind"] for item in steps] == [
        "initial_review",
        "revise",
        "recheck",
        "revise",
        "recheck",
    ]
    assert [item["status"] for item in steps] == ["ok", "ok", "ok", "skipped", "skipped"]
    assert steps[0]["score"] == 64 and steps[2]["score"] == 91
    assert steps[1]["attempts"] == 1

    # 契约②：result 与 RefineOut 同构，含完整 shot（scene_version 供可撤销并入）
    result = body["result"]
    assert result["changed"] is True
    assert (result["initial_score"], result["final_score"]) == (64, 91)
    assert [item["applied"] for item in result["rounds"]] == [True, False]
    assert result["shot"]["id"] == shot["id"]
    assert result["shot"]["scene_version"] == 2
    assert (
        result["shot"]["scene"] == result["shot"]["scene"] and result["shot"]["dsl_status"] == "ok"
    )

    detail = (await client.get(f"/api/projects/{project_id}")).json()
    refined = detail["shots"][2]
    assert refined["scene_version"] == 2 and refined["dsl_status"] == "ok"
    versions = (
        await db.execute(
            select(SceneVersion)
            .where(SceneVersion.shot_id == shot["id"])
            .order_by(SceneVersion.version)
        )
    ).scalars()
    versions = list(versions)
    assert [version.source for version in versions] == ["ai", "ai_refine"]
    assert versions[1].issues[-1]["final_score"] == 91

    # 采纳落库与 result.shot 一致：前端据此并入
    assert refined["scene"] == result["shot"]["scene"]


async def test_refine_job_stops_at_initial_threshold_without_changes(
    client: AsyncClient,
    db: AsyncSession,
    storyboarded_project: dict,
    job_runner: None,
    refine_llm: RefineFakeLLM,
    fake_still_renderer: None,
) -> None:
    shot = storyboarded_project["shots"][0]
    refine_llm.critiques = [{"score": 92, "verdict": "可直接发布", "issues": []}]

    job = await _start_refine_job(client, storyboarded_project["id"], shot["id"])
    await _await_job(job["id"])

    body = await _job_by_id(client, job["id"])
    assert body["status"] == "succeeded"
    assert [item["status"] for item in body["steps"]] == [
        "ok",
        "skipped",
        "skipped",
        "skipped",
        "skipped",
    ]
    assert body["steps"][0]["score"] == 92
    assert body["done"] == 5  # 提前结束也算跑完：finalize 补满进度
    result = body["result"]
    assert result["changed"] is False
    assert result["initial_score"] == result["final_score"] == 92
    assert result["shot"]["id"] == shot["id"]  # 原样返回（契约：succeeded 恒带 shot）
    assert result["shot"]["scene_version"] == 1
    versions = await db.scalar(
        select(func.count()).select_from(SceneVersion).where(SceneVersion.shot_id == shot["id"])
    )
    assert versions == 1  # 没采纳就没有新版本


async def test_refine_job_keeps_original_when_edit_fails_validation(
    client: AsyncClient,
    db: AsyncSession,
    storyboarded_project: dict,
    job_runner: None,
    refine_llm: RefineFakeLLM,
    fake_still_renderer: None,
) -> None:
    shot = storyboarded_project["shots"][0]
    refine_llm.critiques = [
        {
            "score": 60,
            "verdict": "v0",
            "issues": [
                {
                    "severity": "major",
                    "category": "readability",
                    "element_id": None,
                    "problem": "对比度不足",
                    "suggestion": "加深",
                }
            ],
        }
    ]
    refine_llm.invalid_edits = 3  # 3 次校验全部失败

    job = await _start_refine_job(client, storyboarded_project["id"], shot["id"])
    await _await_job(job["id"])

    body = await _job_by_id(client, job["id"])
    assert body["status"] == "succeeded"
    steps = body["steps"]
    assert steps[1]["status"] == "error" and steps[1]["attempts"] == 3
    assert [item["status"] for item in steps] == ["ok", "error", "skipped", "skipped", "skipped"]
    result = body["result"]
    assert result["changed"] is False
    assert "校验" in result["rounds"][0]["note"]
    detail = (await client.get(f"/api/projects/{storyboarded_project['id']}")).json()
    assert detail["shots"][0]["scene"] == shot["scene"]  # 原场景保留


async def test_refine_job_keeps_original_when_score_does_not_improve(
    client: AsyncClient,
    storyboarded_project: dict,
    job_runner: None,
    refine_llm: RefineFakeLLM,
    fake_still_renderer: None,
) -> None:
    shot = storyboarded_project["shots"][0]
    flat = {
        "score": 60,
        "verdict": "原地踏步",
        "issues": [
            {
                "severity": "major",
                "category": "readability",
                "element_id": None,
                "problem": "对比度不足",
                "suggestion": "加深",
            }
        ],
    }
    refine_llm.critiques = [dict(flat), dict(flat), dict(flat)]  # 两轮复评都同分

    job = await _start_refine_job(client, storyboarded_project["id"], shot["id"])
    await _await_job(job["id"])

    body = await _job_by_id(client, job["id"])
    assert body["status"] == "succeeded"
    assert [item["status"] for item in body["steps"]] == ["ok", "ok", "ok", "ok", "ok"]
    assert not any(item.get("status") == "skipped" for item in body["steps"])
    result = body["result"]
    assert result["changed"] is False
    assert (result["initial_score"], result["final_score"]) == (60, 60)
    assert "未超过" in result["rounds"][0]["note"]
    assert result["shot"]["scene_version"] == 1


async def test_refine_job_with_single_round_counts_three_steps(
    client: AsyncClient,
    storyboarded_project: dict,
    job_runner: None,
    refine_llm: RefineFakeLLM,
    fake_still_renderer: None,
) -> None:
    shot = storyboarded_project["shots"][1]
    refine_llm.critiques = [{"score": 95, "verdict": "达标", "issues": []}]

    job = await _start_refine_job(client, storyboarded_project["id"], shot["id"], max_rounds=1)
    await _await_job(job["id"])

    body = await _job_by_id(client, job["id"])
    assert body["status"] == "succeeded"
    assert (body["done"], body["total"]) == (3, 3)  # 2R+1 = 3
    assert len(body["steps"]) == 3


async def test_refine_cancel_without_adoption_leaves_scene_untouched(
    client: AsyncClient,
    db: AsyncSession,
    storyboarded_project: dict,
    job_runner: None,
    refine_llm: RefineFakeLLM,
    fake_still_renderer: None,
) -> None:
    shot = storyboarded_project["shots"][0]
    job_ref: dict[str, str] = {}

    async def cancel_from_within() -> None:
        await _cancel_from_db(job_ref["id"])
        ai_jobs_service._handles[job_ref["id"]].request_cancel()

    refine_llm.hold_critique_after = 0  # 初始评审停闸
    refine_llm.on_critique_park = cancel_from_within

    job = await _start_refine_job(client, storyboarded_project["id"], shot["id"])
    job_ref["id"] = job["id"]
    await _await_job(job["id"])

    body = await _job_by_id(client, job["id"])
    assert body["status"] == "cancelled"
    assert [item["status"] for item in body["steps"]] == [
        "cancelled",
        "cancelled",
        "cancelled",
        "cancelled",
        "cancelled",
    ]
    assert body["current_step"] is None
    assert body["result"] is None  # 无采纳轮：result 按语义留空（契约②）
    detail = (await client.get(f"/api/projects/{storyboarded_project['id']}")).json()
    assert detail["shots"][0]["scene"] == shot["scene"]
    versions = await db.scalar(
        select(func.count()).select_from(SceneVersion).where(SceneVersion.shot_id == shot["id"])
    )
    assert versions == 1


async def test_refine_cancel_after_adoption_backfills_best_version(
    client: AsyncClient,
    db: AsyncSession,
    storyboarded_project: dict,
    job_runner: None,
    refine_llm: RefineFakeLLM,
    fake_still_renderer: None,
) -> None:
    shot = storyboarded_project["shots"][0]
    job_ref: dict[str, str] = {}

    async def cancel_from_within() -> None:
        await _cancel_from_db(job_ref["id"])
        ai_jobs_service._handles[job_ref["id"]].request_cancel()

    refine_llm.critiques = [
        {
            "score": 60,
            "verdict": "v0",
            "issues": [
                {
                    "severity": "major",
                    "category": "readability",
                    "element_id": None,
                    "problem": "对比度不足",
                    "suggestion": "加深",
                }
            ],
        },
        {
            "score": 88,
            "verdict": "v1",
            "issues": [
                {
                    "severity": "minor",
                    "category": "readability",
                    "element_id": None,
                    "problem": "留白略多",
                    "suggestion": "收紧",
                }
            ],
        },
    ]
    refine_llm.hold_critique_after = 2  # 第 1 轮复评返回（88 分采纳）后，第 2 轮复评停闸
    refine_llm.on_critique_park = cancel_from_within

    job = await _start_refine_job(client, storyboarded_project["id"], shot["id"])
    job_ref["id"] = job["id"]
    await _await_job(job["id"])

    body = await _job_by_id(client, job["id"])
    assert body["status"] == "cancelled"
    steps = body["steps"]
    assert [item["status"] for item in steps] == ["ok", "ok", "ok", "ok", "cancelled"]

    # 补写终态（契约②）：result 是完整 RefineOut 且含 shot，changed 恒 True
    result = body["result"]
    assert result["changed"] is True
    assert (result["initial_score"], result["final_score"]) == (60, 88)
    assert result["rounds"][0]["applied"] is True
    assert result["shot"]["id"] == shot["id"]

    detail = (await client.get(f"/api/projects/{storyboarded_project['id']}")).json()
    refined = detail["shots"][0]
    assert refined["scene_version"] == 2
    assert refined["scene"] == result["shot"]["scene"]
    versions = (
        await db.execute(
            select(SceneVersion)
            .where(SceneVersion.shot_id == shot["id"])
            .order_by(SceneVersion.version)
        )
    ).scalars()
    versions = list(versions)
    assert [version.source for version in versions] == ["ai", "ai_refine"]
    assert versions[1].issues[-1]["final_score"] == 88  # 补写版本带截至中断的轨迹


async def test_refine_llm_error_after_adoption_backfills_then_fails(
    client: AsyncClient,
    db: AsyncSession,
    storyboarded_project: dict,
    job_runner: None,
    refine_llm: RefineFakeLLM,
    fake_still_renderer: None,
) -> None:
    shot = storyboarded_project["shots"][0]
    refine_llm.critiques = [
        {
            "score": 60,
            "verdict": "v0",
            "issues": [
                {
                    "severity": "major",
                    "category": "readability",
                    "element_id": None,
                    "problem": "对比度不足",
                    "suggestion": "加深",
                }
            ],
        },
        {
            "score": 88,
            "verdict": "v1",
            "issues": [
                {
                    "severity": "minor",
                    "category": "readability",
                    "element_id": None,
                    "problem": "留白略多",
                    "suggestion": "收紧",
                }
            ],
        },
    ]
    refine_llm.critique_error_after = 2  # 第 1 轮复评返回（已采纳 88 分）后，第 2 轮复评断流

    job = await _start_refine_job(client, storyboarded_project["id"], shot["id"])
    await _await_job(job["id"])

    body = await _job_by_id(client, job["id"])
    assert body["status"] == "failed"
    assert body["error_code"] == "llm_error"
    assert "评审连接被重置" in body["error"]
    assert [item["status"] for item in body["steps"]] == ["ok", "ok", "ok", "ok", "error"]
    result = body["result"]
    assert result["changed"] is True  # 已采纳轮先补写
    assert (result["initial_score"], result["final_score"]) == (60, 88)
    detail = (await client.get(f"/api/projects/{storyboarded_project['id']}")).json()
    assert detail["shots"][0]["scene_version"] == 2


async def test_refine_llm_error_without_adoption_has_empty_result(
    client: AsyncClient,
    db: AsyncSession,
    storyboarded_project: dict,
    job_runner: None,
    refine_llm: RefineFakeLLM,
    fake_still_renderer: None,
) -> None:
    shot = storyboarded_project["shots"][0]
    refine_llm.critique_error_after = 0  # 初始评审就断流
    refine_llm.critique_error = LLMError("连接被重置")

    job = await _start_refine_job(client, storyboarded_project["id"], shot["id"])
    await _await_job(job["id"])

    body = await _job_by_id(client, job["id"])
    assert body["status"] == "failed"
    assert body["error_code"] == "llm_error"
    assert body["result"] is None
    assert [item["status"] for item in body["steps"]] == [
        "error",
        "skipped",
        "skipped",
        "skipped",
        "skipped",
    ]
    assert body["current_step"] is None
    detail = (await client.get(f"/api/projects/{storyboarded_project['id']}")).json()
    assert detail["shots"][0]["scene"] == shot["scene"]


async def test_refine_job_is_mutually_exclusive_with_other_kinds(
    client: AsyncClient,
    db: AsyncSession,
    storyboarded_project: dict,
    paused_jobs: None,
) -> None:
    project_id = storyboarded_project["id"]
    shot_id = storyboarded_project["shots"][0]["id"]
    job = AiJob(
        project_id=project_id,
        kind="ai_refine",
        status="running",
        target_shot_id=shot_id,
        detail={"request": {}},
    )
    db.add(job)
    await db.flush()

    # 唯一索引不分 kind：storyboard 任务发不进去
    response = await client.post(f"/api/projects/{project_id}/ai-jobs", json={"kind": "storyboard"})
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["code"] == "job_already_running"
    assert detail["kind"] == "ai_refine"
    assert detail["job_id"] == job.id

    # 守卫（任务 8）：旧同步 ai-refine 与会写分镜的接口在任务期间 409
    sync_refine = await client.post(f"/api/shots/{shot_id}/ai-refine", json={})
    assert sync_refine.status_code == 409
    assert sync_refine.json()["detail"]["code"] == "project_job_running"
    storyboard_sync = await client.post(f"/api/projects/{project_id}/storyboard")
    assert storyboard_sync.status_code == 409
