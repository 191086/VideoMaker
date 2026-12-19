"""项目相关路由的集成测试：请求校验 → 路由 → 服务层 → 测试库 → 响应模型。

AI 相关端点一律走 Mock 导演，只验证状态流转、持久化与版本记录；
提示词质量由 scripts/acceptance.py 用真实 LLM 验收。
"""

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import RenderJob, SceneVersion

PROJECT_PAYLOAD = {"name": "梯度下降 60 秒", "topic": "梯度下降", "audience": "算法工程师"}


# ---------------------------------------------------------------------------
# CRUD
# ---------------------------------------------------------------------------


async def test_create_project_persists_and_shows_in_detail_and_list(client: AsyncClient) -> None:
    created = await client.post("/api/projects", json=PROJECT_PAYLOAD)

    assert created.status_code == 201
    body = created.json()
    assert body["status"] == "draft"
    assert body["llm_provider"] == "mock"
    assert body["plan"] is None and body["style_preset"] is None

    detail = await client.get(f"/api/projects/{body['id']}")
    assert detail.status_code == 200
    assert detail.json()["shots"] == []

    listed = await client.get("/api/projects")
    assert body["id"] in {item["id"] for item in listed.json()}


async def test_create_project_rejects_empty_name_with_field_path(client: AsyncClient) -> None:
    response = await client.post("/api/projects", json={"name": "", "topic": "梯度下降"})

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "name"]


async def test_unknown_project_returns_404(client: AsyncClient) -> None:
    response = await client.get("/api/projects/missing")

    assert response.status_code == 404
    assert response.json()["detail"] == "项目不存在"


async def test_update_project_only_changes_provided_fields(
    client: AsyncClient, project: dict
) -> None:
    response = await client.patch(
        f"/api/projects/{project['id']}",
        json={"name": "改名", "style_preset": {"palette": "violet"}},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "改名"
    assert body["topic"] == project["topic"]
    assert body["style_preset"] == {"palette": "violet"}


async def test_delete_project_returns_204_then_404(client: AsyncClient, project: dict) -> None:
    assert (await client.delete(f"/api/projects/{project['id']}")).status_code == 204
    assert (await client.get(f"/api/projects/{project['id']}")).status_code == 404


# ---------------------------------------------------------------------------
# 策划 / 脚本 / 分镜
# ---------------------------------------------------------------------------


async def test_generate_plan_stores_mock_plan_and_moves_status_to_planned(
    client: AsyncClient, project: dict
) -> None:
    response = await client.post(f"/api/projects/{project['id']}/plan")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "planned"
    assert body["llm_provider"] == "mock"
    assert body["plan"]["target_duration"] == 60
    assert 3 <= len(body["plan"]["core_points"]) <= 5
    assert body["plan"]["outline"]


async def test_generate_script_creates_ordered_shots_and_replaces_existing_ones(
    client: AsyncClient, project: dict
) -> None:
    first = (await client.post(f"/api/projects/{project['id']}/script")).json()
    assert first["status"] == "scripted"
    shots = first["shots"]
    assert [shot["order_index"] for shot in shots] == list(range(len(shots)))
    assert all(shot["narration"] and shot["dsl_status"] == "none" for shot in shots)

    second = (await client.post(f"/api/projects/{project['id']}/script")).json()
    # 重新生成脚本会替换全部分镜（含已有的场景与配音）
    assert {shot["id"] for shot in second["shots"]}.isdisjoint({shot["id"] for shot in shots})
    assert len(second["shots"]) == len(shots)


async def test_storyboard_without_script_returns_400(client: AsyncClient, project: dict) -> None:
    response = await client.post(f"/api/projects/{project['id']}/storyboard")

    assert response.status_code == 400
    assert "先生成脚本" in response.json()["detail"]


async def test_generate_storyboard_fills_scenes_and_records_first_version(
    client: AsyncClient, project: dict, db: AsyncSession
) -> None:
    scripted = (await client.post(f"/api/projects/{project['id']}/script")).json()
    response = await client.post(f"/api/projects/{project['id']}/storyboard")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "storyboarded"
    assert [shot["id"] for shot in body["shots"]] == [shot["id"] for shot in scripted["shots"]]
    for shot in body["shots"]:
        assert shot["dsl_status"] == "ok" and shot["dsl_errors"] is None
        assert shot["scene"]["scene_id"] == shot["id"]
        assert shot["scene"]["duration"] >= shot["duration"]
        assert shot["scene_version"] == 1

    versions = (await db.execute(select(SceneVersion).order_by(SceneVersion.version))).scalars()
    assert [version.source for version in versions] == ["ai"] * len(body["shots"])


async def test_storyboard_regenerate_bumps_every_version(
    client: AsyncClient, storyboarded_project: dict
) -> None:
    response = await client.post(
        f"/api/projects/{storyboarded_project['id']}/storyboard", json={"regenerate": True}
    )

    assert response.status_code == 200
    count = len(storyboarded_project["shots"])
    assert [shot["scene_version"] for shot in response.json()["shots"]] == [2] * count


# ---------------------------------------------------------------------------
# 样式预设 / 导出 / 排序
# ---------------------------------------------------------------------------


async def test_apply_style_preset_rebuilds_layout_shots_and_records_style_version(
    client: AsyncClient, storyboarded_project: dict
) -> None:
    style = {"palette": "violet", "fontScale": 1.1, "motion": "energetic"}
    project_id = storyboarded_project["id"]
    assert (
        await client.patch(f"/api/projects/{project_id}", json={"style_preset": style})
    ).status_code == 200
    response = await client.post(f"/api/projects/{project_id}/apply-style")

    assert response.status_code == 200
    for shot in response.json()["shots"]:
        assert shot["scene"]["style"] == style
        assert shot["scene_version"] == 2


async def test_apply_style_keeps_hero_title_from_scene_not_shot_title(
    client: AsyncClient, storyboarded_project: dict
) -> None:
    """hero_statement 的标题取场景标题：应用样式重新物化后不能变成分镜标题。"""
    shot = storyboarded_project["shots"][0]
    hero_layout = {"archetype": "hero_statement", "slots": {"headline": "沿负梯度方向更新参数"}}
    scene = {
        "dsl_version": "1.2",
        "scene_id": shot["id"],
        "title": "场景标题",
        "duration": shot["duration"],
        "canvas": {"width": 1080, "height": 1920, "background": "background"},
        "layout": hero_layout,
        "transition": {"type": "fade", "duration": 0.4},
        "narration_ref": shot["id"],
    }
    updated = await client.patch(
        f"/api/shots/{shot['id']}",
        json={"title": "分镜标题", "scene": scene, "layout": hero_layout},
    )
    assert updated.status_code == 200, updated.text

    project_id = storyboarded_project["id"]
    assert (
        await client.patch(
            f"/api/projects/{project_id}", json={"style_preset": {"palette": "violet"}}
        )
    ).status_code == 200
    response = await client.post(f"/api/projects/{project_id}/apply-style")

    assert response.status_code == 200
    applied = next(item for item in response.json()["shots"] if item["id"] == shot["id"])
    title = next(element for element in applied["scene"]["elements"] if element["id"] == "title")
    assert title["props"]["text"] == "场景标题"


async def test_apply_style_without_preset_returns_400(client: AsyncClient, project: dict) -> None:
    response = await client.post(f"/api/projects/{project['id']}/apply-style")

    assert response.status_code == 400
    assert "样式预设" in response.json()["detail"]


async def test_export_without_renderable_shots_returns_400(
    client: AsyncClient, project: dict
) -> None:
    response = await client.post(f"/api/projects/{project['id']}/export")

    assert response.status_code == 400
    assert "先生成分镜场景" in response.json()["detail"]


async def test_export_creates_pending_job_and_dispatches_worker_task(
    client: AsyncClient,
    storyboarded_project: dict,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 只验证任务创建与投递；真正的 Remotion 渲染 + FFmpeg 拼接由 scripts/acceptance.py 验收
    from app.workers.tasks import export as export_tasks

    dispatched: list[str] = []
    monkeypatch.setattr(
        export_tasks.export_project, "delay", lambda job_id: dispatched.append(job_id)
    )
    response = await client.post(f"/api/projects/{storyboarded_project['id']}/export")

    assert response.status_code == 202
    job = response.json()
    assert job["status"] == "pending" and job["progress"] == 0.0
    assert dispatched == [job["id"]]
    stored = (await db.execute(select(RenderJob).where(RenderJob.id == job["id"]))).scalar_one()
    assert stored.project_id == storyboarded_project["id"]
    # 未完成前不允许下载
    assert (await client.get(f"/api/render-jobs/{job['id']}/download")).status_code == 400


async def test_reorder_shots_rewrites_order_and_validates_ids(
    client: AsyncClient, project: dict
) -> None:
    project_id = project["id"]
    scripted = (await client.post(f"/api/projects/{project_id}/script")).json()
    ids = [shot["id"] for shot in scripted["shots"]]

    response = await client.post(
        f"/api/projects/{project_id}/shots/reorder", json={"order": ids[::-1]}
    )
    assert response.status_code == 200
    assert [shot["id"] for shot in response.json()["shots"]] == ids[::-1]
    assert [shot["order_index"] for shot in response.json()["shots"]] == list(range(len(ids)))

    # 必须包含且仅包含全部分镜 id；缺字段同样拒绝
    partial = await client.post(
        f"/api/projects/{project_id}/shots/reorder", json={"order": ids[:-1]}
    )
    assert partial.status_code == 400
    missing = await client.post(f"/api/projects/{project_id}/shots/reorder", json={})
    assert missing.status_code == 400


# ---------------------------------------------------------------------------
# 新增分镜
# ---------------------------------------------------------------------------


async def test_add_shot_appends_to_end_or_after_given_shot(
    client: AsyncClient, project: dict
) -> None:
    project_id = project["id"]
    first = (await client.post(f"/api/projects/{project_id}/shots", json={"title": "一"})).json()
    second = (await client.post(f"/api/projects/{project_id}/shots", json={"title": "二"})).json()
    inserted = (
        await client.post(
            f"/api/projects/{project_id}/shots",
            json={"title": "一点五", "after_shot_id": first["id"]},
        )
    ).json()

    # 默认追加到末尾；指定 after_shot_id 则插入其后并重新编号
    assert (first["order_index"], second["order_index"]) == (0, 1)
    assert inserted["order_index"] == 1
    assert inserted["project_id"] == project_id
    assert inserted["duration"] == 8 and inserted["dsl_status"] == "none"
    detail = (await client.get(f"/api/projects/{project_id}")).json()
    assert [shot["title"] for shot in detail["shots"]] == ["一", "一点五", "二"]
    assert [shot["order_index"] for shot in detail["shots"]] == [0, 1, 2]
