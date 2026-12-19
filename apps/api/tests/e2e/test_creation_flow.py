"""端到端：Mock 导演 + 测试库，走通工作台里的创作主流程。

对应 scripts/acceptance.py 的进程内版本——不依赖真实 LLM、edge-tts、Remotion 与 Celery worker
（静帧渲染以假实现替代），这些外部环节仍由 `uv run python -m scripts.acceptance` 做人工验收。
"""

from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import SceneVersion
from app.services import render as render_service

PROJECT = {"name": "梯度下降 60 秒", "topic": "梯度下降", "audience": "算法工程师"}


async def test_topic_to_storyboard_through_the_workbench_flow(client: AsyncClient) -> None:
    # 1. 新建项目
    created = await client.post("/api/projects", json=PROJECT)
    assert created.status_code == 201
    project_id = created.json()["id"]
    assert created.json()["status"] == "draft"

    # 2. 生成策划：Mock 导演给出 60 秒的提纲
    planned = (await client.post(f"/api/projects/{project_id}/plan")).json()
    assert planned["status"] == "planned"
    assert planned["llm_provider"] == "mock"
    assert planned["plan"]["target_duration"] == 60
    assert 3 <= len(planned["plan"]["core_points"]) <= 5
    # 策划覆盖 PRD §5.2.2 的各个部分；只重新生成开场钩子时其余部分保持不变。
    plan = planned["plan"]
    assert plan["hook"] and plan["narrative_logic"] and plan["visual_suggestions"]
    rehooked = (
        await client.post(f"/api/projects/{project_id}/plan", json={"section": "hook"})
    ).json()["plan"]
    assert rehooked["hook"] != plan["hook"]
    assert {k: v for k, v in rehooked.items() if k != "hook"} == {
        k: v for k, v in plan.items() if k != "hook"
    }

    # 3. 生成脚本：总时长接近目标，每个镜头带核心知识点与转场，分镜还没有场景
    scripted = (await client.post(f"/api/projects/{project_id}/script")).json()
    shots = scripted["shots"]
    assert scripted["status"] == "scripted"
    assert 45 <= sum(shot["duration"] for shot in shots) <= 75
    assert all(
        shot["narration"] and shot["key_message"] and shot["scene"] is None for shot in shots
    )

    # 4. 生成分镜：每个分镜都拿到通过校验、可直接渲染的 Scene，并记下第一个版本
    boarded = (await client.post(f"/api/projects/{project_id}/storyboard")).json()
    assert boarded["status"] == "storyboarded"
    assert [shot["id"] for shot in boarded["shots"]] == [shot["id"] for shot in shots]
    for before, after in zip(shots, boarded["shots"], strict=True):
        assert after["dsl_status"] == "ok" and after["dsl_errors"] is None
        assert after["scene_version"] == 1
        assert after["scene"]["scene_id"] == after["id"]
        assert after["scene"]["title"] == before["title"]
        assert after["scene"]["canvas"] == {
            "width": 1080,
            "height": 1920,
            "background": "background",
        }
        assert after["scene"]["duration"] >= after["duration"]
        # 脚本给这个镜头的转场写进了场景。
        assert after["scene"]["transition"]["type"] == before["transition"]

    # 5. 工作台里改旁白：场景保留；重新打开项目能看到全部状态
    edited = await client.patch(f"/api/shots/{shots[0]['id']}", json={"narration": "换一段旁白"})
    assert edited.status_code == 200
    assert edited.json()["scene"] == boarded["shots"][0]["scene"]

    reopened = (await client.get(f"/api/projects/{project_id}")).json()
    assert reopened["status"] == "storyboarded"
    assert reopened["shots"][0]["narration"] == "换一段旁白"
    assert all(shot["dsl_status"] == "ok" for shot in reopened["shots"])


async def test_ai_refine_loop_improves_scene_and_records_trace(
    client: AsyncClient,
    storyboarded_project: dict,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    # 评审静帧依赖 Remotion CLI：这里只替换渲染这一步，评审 → 修改 → 复评的回路与落库走真实代码
    def fake_render_still(props: dict, out_path: Path, frame: int) -> None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(b"png")

    monkeypatch.setattr(render_service, "renders_root", lambda: tmp_path)
    monkeypatch.setattr(render_service, "render_still", fake_render_still)
    shot = storyboarded_project["shots"][2]

    response = await client.post(f"/api/shots/{shot['id']}/ai-refine", json={"max_rounds": 2})

    assert response.status_code == 200, response.text
    body = response.json()
    # Mock 评审：首评 64 分并给出可修复的问题，修改后复评 91 分达标
    assert body["changed"] is True
    assert (body["initial_score"], body["final_score"]) == (64, 91)
    assert [item["applied"] for item in body["rounds"]] == [True, False]
    assert body["shot"]["dsl_status"] == "ok"
    assert body["shot"]["scene_version"] == 2

    # 回路轨迹随新版本落库：两轮记录 + 末尾一项最终结果
    versions = (
        await db.execute(
            select(SceneVersion)
            .where(SceneVersion.shot_id == shot["id"])
            .order_by(SceneVersion.version)
        )
    ).scalars()
    versions = list(versions)
    assert [version.source for version in versions] == ["ai", "ai_refine"]
    trace = versions[1].issues
    assert [item["round"] for item in trace[:-1]] == [1, 2]
    assert trace[0]["issues"][0]["problem"]
    assert trace[-1]["final_score"] == 91

    # 重新打开项目：优化结果已持久化
    reopened = (await client.get(f"/api/projects/{storyboarded_project['id']}")).json()
    assert reopened["shots"][2]["scene"] == body["shot"]["scene"]
