"""项目相关路由的集成测试：请求校验 → 路由 → 服务层 → 测试库 → 响应模型。

AI 相关端点一律走 Mock 导演，只验证状态流转、持久化与版本记录；
提示词质量由 scripts/acceptance.py 用真实 LLM 验收。
"""

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Project, RenderJob, SceneVersion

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


async def test_create_project_needs_a_topic_and_falls_back_to_it_for_the_name(
    client: AsyncClient,
) -> None:
    missing = await client.post("/api/projects", json={"name": "只有名字"})

    assert missing.status_code == 422
    assert "技术主题" in missing.json()["detail"][0]["msg"]

    # 项目名留空用主题；主题也可以只写在创作要求里。
    unnamed = (await client.post("/api/projects", json={"topic": "梯度下降"})).json()
    assert unnamed["name"] == "梯度下降"
    from_brief = (await client.post("/api/projects", json={"brief": {"topic": "动量法"}})).json()
    assert from_brief["name"] == "动量法" and from_brief["topic"] == "动量法"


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
# 内容输入与创作要求（PRD §5.2.1）
# ---------------------------------------------------------------------------

# PRD §5.2.1 的例子：一段话里同时有主题、时长、重点与表达方式。
REQUEST = {
    "kind": "text",
    "content": (
        "从零开始讲解 GAE（广义优势估计），\n"
        "重点介绍数学推导和计算过程，\n"
        "制作一条 90 秒左右的抖音科普视频。"
    ),
}
INFERRED = {
    "topic": "inferred",
    "audience": "inferred",
    "target_duration": "inferred",
    "focus_points": "inferred",
    "tone": "inferred",
    "aspect_ratio": "inferred",
}


async def test_extract_brief_returns_inferred_fields_and_keeps_explicit_ones(
    client: AsyncClient,
) -> None:
    response = await client.post(
        "/api/projects/extract-brief", json={**REQUEST, "explicit": {"audience": "算法工程师"}}
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert "GAE" in body["brief"]["topic"]
    assert body["brief"]["target_duration"] == 90
    assert body["brief"]["tone"] == "技术科普"
    assert body["brief"]["focus_points"][0] == "数学推导和计算过程"
    assert body["brief"]["aspect_ratio"] == "9:16"
    assert body["name"]
    # 用户已经填好的受众以用户为准，并记为显式；其余都是推断。
    assert body["brief"]["audience"] == "算法工程师"
    assert body["origins"] == {**INFERRED, "audience": "explicit"}


async def test_extract_brief_validates_the_input(client: AsyncClient) -> None:
    unknown_kind = await client.post(
        "/api/projects/extract-brief", json={"kind": "pdf", "content": "论文"}
    )
    assert unknown_kind.status_code == 422
    assert unknown_kind.json()["detail"][0]["loc"] == ["body", "kind"]
    empty = await client.post("/api/projects/extract-brief", json={"kind": "text", "content": " "})
    assert empty.status_code == 422 or empty.status_code == 400
    # 输入里要了横屏就提取成 16:9（横屏已接上）；没说时仍是默认的竖屏。
    wide = await client.post(
        "/api/projects/extract-brief", json={"kind": "text", "content": "做一条 16:9 的横屏视频"}
    )
    assert wide.status_code == 200
    assert wide.json()["brief"]["aspect_ratio"] == "16:9"
    assert wide.json()["origins"]["aspect_ratio"] == "inferred"
    portrait = await client.post(
        "/api/projects/extract-brief", json={"kind": "text", "content": "讲讲梯度下降"}
    )
    assert portrait.json()["brief"]["aspect_ratio"] == "9:16"
    # 不认识的输出比例在请求校验时就被拒绝。
    square = await client.post(
        "/api/projects/extract-brief",
        json={"kind": "text", "content": "随便", "explicit": {"aspect_ratio": "1:1"}},
    )
    assert square.status_code == 422


async def test_create_project_keeps_the_source_and_the_brief_with_origins(
    client: AsyncClient,
) -> None:
    extracted = (await client.post("/api/projects/extract-brief", json=REQUEST)).json()
    response = await client.post(
        "/api/projects",
        json={
            "name": extracted["name"],
            "source_kind": REQUEST["kind"],
            "source_content": REQUEST["content"],
            "brief": extracted["brief"],
            "origins": extracted["origins"],
        },
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["source_kind"] == "text"
    assert body["topic"] == extracted["brief"]["topic"]
    assert body["brief"] == extracted["brief"]
    assert body["origins"] == INFERRED
    assert body["aspect_ratio"] == "9:16"
    detail = (await client.get(f"/api/projects/{body['id']}")).json()
    assert detail["brief"] == extracted["brief"] and detail["origins"] == INFERRED

    # 只给主题的老用法不变：没有创作要求，也没有原始输入。
    plain = (await client.post("/api/projects", json=PROJECT_PAYLOAD)).json()
    assert plain["brief"] is None and plain["origins"] is None
    assert plain["source_kind"] is None

    # 自己填的创作要求：主题与受众是用户建的，记为显式；brief 里的主题写到 topic 列上。
    typed = (
        await client.post(
            "/api/projects",
            json={**PROJECT_PAYLOAD, "brief": {"topic": "动量法", "target_duration": 90}},
        )
    ).json()
    assert typed["topic"] == "动量法"
    assert typed["brief"]["target_duration"] == 90
    assert typed["origins"] == {**INFERRED, "topic": "explicit", "audience": "explicit"}
    assert typed["brief"]["topic"] == "动量法" and typed["brief"]["audience"] == "算法工程师"


async def test_editing_the_brief_syncs_topic_and_audience(
    client: AsyncClient, project: dict
) -> None:
    response = await client.patch(
        f"/api/projects/{project['id']}",
        json={
            "brief": {
                "topic": "动量法",
                "audience": "",
                "target_duration": 45,
                "focus_points": ["动量项的作用"],
                "tone": "深度解析",
                "aspect_ratio": "9:16",
            },
            "origins": {**INFERRED, "topic": "explicit", "tone": "explicit"},
        },
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["topic"] == "动量法"
    assert body["brief"] == {
        "topic": "动量法",
        "audience": "",
        "target_duration": 45,
        "focus_points": ["动量项的作用"],
        "tone": "深度解析",
        "aspect_ratio": "9:16",
    }
    assert body["origins"] == {**INFERRED, "topic": "explicit", "tone": "explicit"}
    # 不认识的表达方式直接拒绝，不悄悄换成别的。
    invalid = await client.patch(
        f"/api/projects/{project['id']}", json={"brief": {"tone": "随口一说"}}
    )
    assert invalid.status_code == 422
    assert invalid.json()["detail"][0]["loc"] == ["body", "brief", "tone"]


async def test_plan_takes_its_duration_from_the_brief_until_one_exists(
    client: AsyncClient,
) -> None:
    created = (
        await client.post(
            "/api/projects", json={**PROJECT_PAYLOAD, "brief": {"target_duration": 90}}
        )
    ).json()
    path = f"/api/projects/{created['id']}"

    planned = (await client.post(f"{path}/plan")).json()
    assert planned["plan"]["target_duration"] == 90
    # 有了策划之后以策划为准（重新生成不会改掉用户定好的时长）。
    edited = (
        await client.patch(path, json={"plan": {**planned["plan"], "target_duration": 120}})
    ).json()
    assert edited["plan"]["target_duration"] == 120
    assert (await client.post(f"{path}/plan")).json()["plan"]["target_duration"] == 120


async def test_existing_script_becomes_shots_without_being_rewritten(
    client: AsyncClient, project: dict
) -> None:
    script = "大家好，今天讲动量法。\n\n它让更新带上之前的速度。\n\n学习率决定步长。"
    created = (
        await client.post(
            "/api/projects",
            json={
                "name": "动量法",
                "topic": "动量法",
                "source_kind": "script",
                "source_content": script,
            },
        )
    ).json()

    imported = await client.post(f"/api/projects/{created['id']}/import-script")

    assert imported.status_code == 200, imported.text
    body = imported.json()
    assert body["status"] == "scripted" and body["llm_provider"] == "mock"
    # 旁白就是脚本原话，一个段落一镜。
    assert [shot["narration"] for shot in body["shots"]] == script.split("\n\n")
    assert [shot["order_index"] for shot in body["shots"]] == [0, 1, 2]
    assert all(shot["scene"] is None for shot in body["shots"])
    assert body["duration"] == sum(shot["duration"] for shot in body["shots"])
    # 没有带脚本的项目不能导入。
    missing = await client.post(f"/api/projects/{project['id']}/import-script")
    assert missing.status_code == 400
    assert "没有带视频脚本" in missing.json()["detail"]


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


async def test_plan_honours_the_requested_duration_and_keeps_it_when_regenerating(
    client: AsyncClient, project: dict
) -> None:
    path = f"/api/projects/{project['id']}/plan"
    planned = (await client.post(path, json={"target_duration": 90})).json()
    assert planned["plan"]["target_duration"] == 90
    # 没再指定时长时沿用已有策划的时长：重新生成不该把用户定好的时长改掉。
    again = (await client.post(path)).json()
    assert again["plan"]["target_duration"] == 90
    assert (await client.post(path, json={"target_duration": 5})).status_code == 422


async def test_regenerating_a_plan_section_only_rewrites_that_section(
    client: AsyncClient, project: dict
) -> None:
    path = f"/api/projects/{project['id']}/plan"
    plan = (await client.post(path)).json()["plan"]
    for section in (
        "title",
        "core_points",
        "narrative_logic",
        "outline",
        "visual_suggestions",
        "hook",
    ):
        response = await client.post(path, json={"section": section})
        assert response.status_code == 200, response.text
        rewritten = response.json()["plan"]
        # 只有指定的部分变了，其余（包括用户定好的时长）保持原样。
        assert rewritten[section] != plan[section]
        assert rewritten[section]
        assert {key: value for key, value in rewritten.items() if key != section} == {
            key: value for key, value in plan.items() if key != section
        }
        plan = rewritten


async def test_plan_section_needs_an_existing_plan_and_a_known_section(
    client: AsyncClient, project: dict
) -> None:
    path = f"/api/projects/{project['id']}/plan"
    missing = await client.post(path, json={"section": "hook"})
    assert missing.status_code == 400
    assert "先生成完整策划" in missing.json()["detail"]
    unknown = await client.post(path, json={"section": "target_duration"})
    assert unknown.status_code == 422
    assert unknown.json()["detail"][0]["loc"] == ["body", "section"]


async def test_editing_the_plan_stores_it_normalized_and_fills_legacy_plans(
    client: AsyncClient, project: dict, db: AsyncSession
) -> None:
    path = f"/api/projects/{project['id']}"
    response = await client.patch(
        path,
        json={
            "plan": {
                "title": "手写标题",
                "core_points": [" 观点一 ", "", "观点一", "观点二"],
                "outline": [{"title": "开场", "goal": "抛出问题"}],
                "target_duration": 45,
            },
            "audience": "初学者",
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["plan"] == {
        "title": "手写标题",
        "core_points": ["观点一", "观点二"],
        "narrative_logic": "",
        "outline": [{"title": "开场", "goal": "抛出问题"}],
        "target_duration": 45,
        "visual_suggestions": [],
        "hook": "",
    }
    # 目标受众是项目字段，和策划在同一个面板里编辑。
    assert response.json()["audience"] == "初学者"

    invalid = await client.patch(path, json={"plan": {"target_duration": 5}})
    assert invalid.status_code == 422
    assert invalid.json()["detail"][0]["loc"] == ["body", "plan", "target_duration"]

    # 字段补全之前存下的策划：读到时补齐，脚本生成拿到的也是完整形态。
    stored = await db.get(Project, project["id"])
    stored.plan = {"title": "旧策划", "core_points": ["a"], "outline": [], "target_duration": 60}
    await db.commit()
    read = (await client.get(path)).json()["plan"]
    assert read["title"] == "旧策划"
    assert read["narrative_logic"] == "" and read["visual_suggestions"] == [] and read["hook"] == ""


async def test_script_shots_carry_key_message_and_transition(
    client: AsyncClient, project: dict
) -> None:
    await client.post(f"/api/projects/{project['id']}/plan")
    shots = (await client.post(f"/api/projects/{project['id']}/script")).json()["shots"]
    assert all(shot["key_message"] for shot in shots)
    assert [shot["transition"] for shot in shots] == [
        "fade",
        "slide",
        "slide",
        "none",
        "wipe",
        "fade",
    ]


async def test_storyboard_writes_each_shot_transition_into_its_scene(
    client: AsyncClient, project: dict
) -> None:
    base = f"/api/projects/{project['id']}"
    await client.post(f"{base}/plan")
    scripted = (await client.post(f"{base}/script")).json()
    boarded = (await client.post(f"{base}/storyboard")).json()
    for before, after in zip(scripted["shots"], boarded["shots"], strict=True):
        kind = before["transition"]
        assert after["scene"]["transition"]["type"] == kind
        # 时长沿用场景里已有的值（Mock 场景带 0.4 秒）；没有转场就没有时长。
        expected = 0 if kind == "none" else after["scene"]["transition"]["duration"]
        assert after["scene"]["transition"] == {"type": kind, "duration": expected}
        assert kind == "none" or expected > 0


async def test_changing_a_shot_transition_updates_its_scene_and_records_a_version(
    client: AsyncClient, storyboarded_project: dict
) -> None:
    shot = storyboarded_project["shots"][1]
    response = await client.patch(f"/api/shots/{shot['id']}", json={"transition": "wipe"})

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["transition"] == "wipe"
    assert body["scene"]["transition"]["type"] == "wipe"
    # 除了转场，画面内容不变。
    strip = lambda scene: {key: value for key, value in scene.items() if key != "transition"}  # noqa: E731
    assert strip(body["scene"]) == strip(shot["scene"])
    assert body["scene_version"] == shot["scene_version"] + 1
    assert (
        await client.patch(f"/api/shots/{shot['id']}", json={"transition": "spin"})
    ).status_code == 422


async def test_key_message_can_be_edited_without_touching_the_scene(
    client: AsyncClient, storyboarded_project: dict
) -> None:
    shot = storyboarded_project["shots"][0]
    response = await client.patch(
        f"/api/shots/{shot['id']}", json={"key_message": "改写后的知识点"}
    )

    assert response.status_code == 200, response.text
    assert response.json()["key_message"] == "改写后的知识点"
    assert response.json()["scene"] == shot["scene"]
    assert response.json()["scene_version"] == shot["scene_version"]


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
# 技术内容审核（PRD §5.2.5）
# ---------------------------------------------------------------------------


async def test_review_returns_graded_issues(client: AsyncClient, project: dict) -> None:
    base = f"/api/projects/{project['id']}"
    await client.post(f"{base}/plan")
    await client.post(f"{base}/script")

    response = await client.post(f"{base}/review")
    assert response.status_code == 200, response.text
    body = response.json()
    # Mock 审核：干净脚本只有 suggestion（不影响生成），分级与计数一致。
    assert body["counts"]["errors"] == 0
    assert body["counts"]["suggestions"] >= 1
    assert body["llm_provider"] == "mock"
    assert all(issue["level"] in ("error", "warning", "suggestion") for issue in body["issues"])
    assert all({"level", "code", "message", "shotIndex"} <= set(issue) for issue in body["issues"])


async def test_review_without_script_returns_400(client: AsyncClient, project: dict) -> None:
    response = await client.post(f"/api/projects/{project['id']}/review")

    assert response.status_code == 400
    assert "先生成脚本" in response.json()["detail"]


async def test_storyboard_blocked_by_review_errors_until_confirmed(
    client: AsyncClient, project: dict
) -> None:
    base = f"/api/projects/{project['id']}"
    await client.post(f"{base}/plan")
    scripted = (await client.post(f"{base}/script")).json()
    # 给一个镜头写上无依据的性能结论：审核必须报 error 并阻止生成分镜。
    shot = scripted["shots"][1]
    patched = await client.patch(
        f"/api/shots/{shot['id']}", json={"narration": "调参之后准确率提升 100%"}
    )
    assert patched.status_code == 200, patched.text

    blocked = await client.post(f"{base}/storyboard")
    assert blocked.status_code == 409, blocked.text
    detail = blocked.json()["detail"]
    assert "审核" in detail["message"]
    errors = [issue for issue in detail["issues"] if issue["level"] == "error"]
    assert errors and errors[0]["shotIndex"] == 1
    # 没有任何场景被生成。
    current = (await client.get(base)).json()
    assert all(current_shot["scene"] is None for current_shot in current["shots"])

    confirmed = await client.post(f"{base}/storyboard", json={"confirmReviewErrors": True})
    assert confirmed.status_code == 200, confirmed.text
    assert all(shot_["dsl_status"] == "ok" for shot_ in confirmed.json()["shots"])


async def test_storyboard_applies_matched_scene_template(
    client: AsyncClient, project: dict
) -> None:
    """组合优先（PRD §5.4）：镜头命中场景模板时按模板骨架生成（Mock 与真实 LLM 同源）。"""
    base = f"/api/projects/{project['id']}"
    await client.post(f"{base}/plan")
    scripted = (await client.post(f"{base}/script")).json()
    # 默认脚本里讲「梯度下降 / 学习率」的镜头命中 gradient_descent_curve 模板。
    shot = scripted["shots"][1]
    patched = await client.patch(
        f"/api/shots/{shot['id']}",
        json={
            "title": "损失曲线上的迭代",
            "key_message": "梯度下降沿损失曲线迭代更新参数，学习率决定步长",
        },
    )
    assert patched.status_code == 200, patched.text

    boarded = (await client.post(f"{base}/storyboard")).json()
    target = next(item for item in boarded["shots"] if item["id"] == shot["id"])
    scene = target["scene"]
    # 模板骨架是 curve_annotation 原型；动画里有 track 驱动的步数字幕。
    assert any(element["id"] == "caption" for element in scene.get("elements", [])), (
        "模板的 caption 槽位物化成元素"
    )
    kinds = {anim["type"] for anim in scene.get("animations", [])}
    assert "track" in kinds


async def test_storyboard_skips_review_on_regenerate(
    client: AsyncClient, storyboarded_project: dict
) -> None:
    """重新生成不重跑审核门禁：旁白没变（之前生成过场景说明已经过了这道关口）。"""
    project_id = storyboarded_project["id"]
    shot = storyboarded_project["shots"][0]
    patched = await client.patch(
        f"/api/shots/{shot['id']}", json={"narration": "这一步必然收敛，效果提升 100%"}
    )
    assert patched.status_code == 200, patched.text

    response = await client.post(
        f"/api/projects/{project_id}/storyboard", json={"regenerate": True}
    )
    assert response.status_code == 200, response.text
    assert [s["scene_version"] for s in response.json()["shots"]] == [2] * len(
        storyboarded_project["shots"]
    )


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


async def test_narrative_pattern_organizes_plan_and_script(
    client: AsyncClient, db: AsyncSession
) -> None:
    """叙事节拍（PRD 第三阶段）：outline 与镜头按节拍序列组织（Mock 与真实 LLM 同源）。"""
    created = await client.post(
        "/api/projects",
        json={
            "name": "谜题式 NMS",
            "topic": "NMS",
            "audience": "算法工程师",
            "narrative_pattern": "puzzle",
        },
    )
    assert created.status_code == 201, created.text
    pid = created.json()["id"]

    planned = await client.post(f"/api/projects/{pid}/plan")
    assert planned.status_code == 200, planned.text
    outline_titles = [step["title"] for step in planned.json()["plan"]["outline"]]
    # 谜题型节拍：outline 的段落就是节拍名（谜题 → 线索 → 反转 → 原理 → 收束）。
    assert outline_titles == ["谜题", "线索", "反转", "原理", "收束"]

    scripted = await client.post(f"/api/projects/{pid}/script")
    assert scripted.status_code == 200, scripted.text
    shot_titles = [shot["title"] for shot in scripted.json()["shots"]]
    assert shot_titles == ["谜题", "线索", "反转", "原理", "收束"]


async def test_unknown_narrative_pattern_is_rejected(client: AsyncClient, project: dict) -> None:
    response = await client.patch(
        f"/api/projects/{project['id']}", json={"narrative_pattern": "vlog"}
    )
    assert response.status_code == 400
    assert "叙事节拍" in response.json()["detail"]

    ok = await client.patch(
        f"/api/projects/{project['id']}", json={"narrative_pattern": "derivation"}
    )
    assert ok.status_code == 200
    assert ok.json()["narrative_pattern"] == "derivation"


async def test_apply_style_without_preset_returns_400(client: AsyncClient, project: dict) -> None:
    response = await client.post(f"/api/projects/{project['id']}/apply-style")

    assert response.status_code == 400
    assert "样式预设" in response.json()["detail"]


async def test_landscape_project_renders_every_scene_on_a_wide_canvas(
    client: AsyncClient,
) -> None:
    """横屏项目（PRD §5.8.1）：画布 1920×1080，每个分镜场景都按横屏的安全区与分区排版。"""
    created = await client.post(
        "/api/projects",
        json={**PROJECT_PAYLOAD, "brief": {"aspect_ratio": "16:9", "target_duration": 60}},
    )
    assert created.status_code == 201, created.text
    project = created.json()
    assert project["aspect_ratio"] == "16:9"
    assert project["brief"]["aspect_ratio"] == "16:9"
    assert project["origins"]["aspect_ratio"] == "inferred"

    for step in ("plan", "script", "storyboard"):
        response = await client.post(f"/api/projects/{project['id']}/{step}")
        assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "storyboarded"
    assert body["aspect_ratio"] == "16:9"
    for shot in body["shots"]:
        assert shot["dsl_status"] == "ok", shot["dsl_errors"]
        assert shot["scene"]["canvas"] == {
            "width": 1920,
            "height": 1080,
            "background": "background",
        }
        for element in shot["scene"]["elements"]:
            props = element["props"]
            if element["type"] == "arrow":
                xs, ys = (props["x1"], props["x2"]), (props["y1"], props["y2"])
            else:
                xs, ys = (
                    (props["x"], props["x"] + props["width"]),
                    (
                        props["y"],
                        props["y"] + props["height"],
                    ),
                )
            assert 96 <= min(xs) and max(xs) <= 1824, (shot["id"], element["id"])
            assert 48 <= min(ys) and max(ys) <= 912, (shot["id"], element["id"])

    # 全片画布统一，才能拼成一条横屏视频。
    stored = await client.get(f"/api/projects/{project['id']}")
    assert stored.json()["aspect_ratio"] == "16:9"


async def test_aspect_ratio_is_locked_once_scenes_exist(client: AsyncClient, project: dict) -> None:
    """输出比例决定全片画布：生成分镜场景之前可以改，之后改会让新旧场景的画布对不上。"""

    def brief(ratio: str) -> dict:
        return {
            "topic": "梯度下降",
            "audience": "算法工程师",
            "target_duration": 60,
            "focus_points": [],
            "tone": "技术讲解",
            "aspect_ratio": ratio,
        }

    switched = await client.patch(
        f"/api/projects/{project['id']}",
        json={"brief": brief("16:9"), "origins": {**INFERRED, "aspect_ratio": "explicit"}},
    )
    assert switched.status_code == 200, switched.text
    assert switched.json()["aspect_ratio"] == "16:9"

    # 只生成了脚本（场景还没有）时仍可以改回去。
    assert (await client.post(f"/api/projects/{project['id']}/script")).status_code == 200
    back = await client.patch(f"/api/projects/{project['id']}", json={"brief": brief("9:16")})
    assert back.status_code == 200, back.text
    assert back.json()["aspect_ratio"] == "9:16"

    storyboarded = await client.post(f"/api/projects/{project['id']}/storyboard")
    assert storyboarded.status_code == 200, storyboarded.text
    refused = await client.patch(f"/api/projects/{project['id']}", json={"brief": brief("16:9")})
    assert refused.status_code == 400
    assert "输出比例不能改成 16:9" in refused.json()["detail"]
    # 被拒绝的修改不落库：比例仍是 9:16。
    unchanged = (await client.get(f"/api/projects/{project['id']}")).json()
    assert unchanged["aspect_ratio"] == "9:16"
    # 比例没变的编辑照常保存。
    same = await client.patch(
        f"/api/projects/{project['id']}", json={"brief": {**brief("9:16"), "topic": "动量法"}}
    )
    assert same.status_code == 200, same.text
    assert same.json()["topic"] == "动量法"


async def test_export_checks_report_static_issues_and_render_shot_validates_input(
    client: AsyncClient, project: dict, db: AsyncSession
) -> None:
    """导出前检查（PRD §5.8.4）逐镜列静态问题；单独渲染（§5.8.2）先校验输入。

    真实的 Remotion 渲染由 scripts/acceptance.py 验收，测试不真跑。
    """
    from sqlalchemy import select as sa_select

    from app.models import Shot

    # 加一个分镜：有旁白、没有配音 → 音频缺失警告。
    response = await client.post(
        f"/api/projects/{project['id']}/shots", json={"narration": "一段旁白。"}
    )
    assert response.status_code == 201, response.text
    checks = await client.get(f"/api/projects/{project['id']}/export-checks")
    assert checks.status_code == 200
    body = checks.json()
    assert body["errors"] >= 1
    codes = [issue["code"] for issue in body["issues"]]
    assert "empty_scene" in codes and "narration_without_audio" in codes

    # 单独渲染：没有场景时 400（响应里带上新建分镜的 id）。
    shot_id = response.json()["id"]
    no_scene = await client.post(f"/api/shots/{shot_id}/render")
    assert no_scene.status_code == 400

    # 给分镜一个场景与配音元数据：再渲染会走真实 Remotion（测试禁止），所以只验证校验逻辑
    # 到「有场景但无配音」这一层——配音缺失的 400。
    shot_row = (await db.execute(sa_select(Shot).where(Shot.id == shot_id))).scalar_one()
    shot_row.scene = {
        "scene_id": shot_id,
        "title": "示例",
        "duration": 5,
        "canvas": {"width": 1080, "height": 1920},
        "elements": [
            {
                "id": "title",
                "type": "text",
                "props": {"x": 80, "y": 220, "width": 920, "height": 90, "text": "你好"},
            }
        ],
        "animations": [],
    }
    shot_row.dsl_status = "ok"
    await db.commit()
    no_audio = await client.post(f"/api/shots/{shot_id}/render")
    assert no_audio.status_code == 400
    assert "没有配音" in no_audio.json()["detail"]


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


# ---------------------------------------------------------------------------
# 项目基本信息：描述、总时长、画幅比例
# ---------------------------------------------------------------------------


async def test_new_project_reports_basic_info(client: AsyncClient, project: dict) -> None:
    """PRD §5.1 的项目基本信息：描述、时长、画幅比例与封面都从同一个响应里读。"""
    assert project["description"] is None
    assert project["duration"] == 0
    assert project["aspect_ratio"] == "9:16"
    assert project["cover_url"] is None

    updated = await client.patch(
        f"/api/projects/{project['id']}", json={"description": "给初学者讲清楚梯度下降"}
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["description"] == "给初学者讲清楚梯度下降"

    created = await client.post(
        "/api/projects",
        json={"name": "带描述的项目", "topic": "Attention", "description": "创建时就带上描述"},
    )
    assert created.status_code == 201
    assert created.json()["description"] == "创建时就带上描述"


async def test_project_duration_tracks_its_shots(
    client: AsyncClient, storyboarded_project: dict
) -> None:
    """项目总时长 = 全部分镜时长之和；改分镜时长、增删分镜后跟着更新。"""
    pid = storyboarded_project["id"]
    expected = sum(shot["duration"] for shot in storyboarded_project["shots"])
    detail = (await client.get(f"/api/projects/{pid}")).json()
    assert detail["duration"] == pytest.approx(expected)
    # 列表接口也带总时长，卡片不必逐个拉详情。
    listed = next(item for item in (await client.get("/api/projects")).json() if item["id"] == pid)
    assert listed["duration"] == pytest.approx(expected)

    shot = detail["shots"][0]
    rescaled = await client.patch(
        f"/api/shots/{shot['id']}", json={"duration": shot["duration"] + 7.5}
    )
    assert rescaled.status_code == 200, rescaled.text
    after_edit = (await client.get(f"/api/projects/{pid}")).json()["duration"]
    assert after_edit == pytest.approx(expected + 7.5)

    added = await client.post(f"/api/projects/{pid}/shots", json={"title": "新分镜", "duration": 5})
    assert added.status_code == 201
    assert (await client.get(f"/api/projects/{pid}")).json()["duration"] == pytest.approx(
        expected + 7.5 + 5
    )

    assert (await client.delete(f"/api/shots/{added.json()['id']}")).status_code == 204
    assert (await client.get(f"/api/projects/{pid}")).json()["duration"] == pytest.approx(
        expected + 7.5
    )


async def test_duplicate_project_clones_shots_scenes_and_history(
    client: AsyncClient, db: AsyncSession, storyboarded_project: dict
) -> None:
    """复制是独立的副本：分镜、场景、配音引用与版本历史都在，原项目不受影响。"""
    source = storyboarded_project
    await client.patch(f"/api/projects/{source['id']}", json={"description": "原项目的描述"})
    # 叙事节拍是项目级设置：副本必须带上（回归：duplicate_project 漏拷 narrative_pattern）。
    patched = await client.patch(
        f"/api/projects/{source['id']}", json={"narrative_pattern": "puzzle"}
    )
    assert patched.status_code == 200, patched.text

    response = await client.post(f"/api/projects/{source['id']}/duplicate")
    assert response.status_code == 201, response.text
    clone = response.json()

    assert clone["id"] != source["id"]
    assert clone["name"] == f"{source['name']} 副本"
    assert clone["status"] == source["status"]
    assert clone["description"] == "原项目的描述"
    assert clone["narrative_pattern"] == "puzzle"
    assert clone["plan"] == source["plan"]
    assert clone["duration"] == pytest.approx(source["duration"])
    assert len(clone["shots"]) == len(source["shots"])

    for original, copied in zip(source["shots"], clone["shots"], strict=True):
        assert copied["id"] != original["id"]
        assert copied["project_id"] == clone["id"]
        assert copied["order_index"] == original["order_index"]
        assert copied["title"] == original["title"]
        assert copied["narration"] == original["narration"]
        assert copied["duration"] == original["duration"]
        assert copied["scene_version"] == original["scene_version"]
        assert copied["dsl_status"] == original["dsl_status"]
        # 场景内容逐项相同，只是指向新的分镜 id。
        assert copied["scene"] == {
            **original["scene"],
            "scene_id": copied["id"],
            "narration_ref": copied["id"],
        }

    # 版本历史一并复制，且同样指向新的分镜 id。
    for original, copied in zip(source["shots"], clone["shots"], strict=True):
        old_versions = (
            (await db.execute(select(SceneVersion).where(SceneVersion.shot_id == original["id"])))
            .scalars()
            .all()
        )
        new_versions = (
            (await db.execute(select(SceneVersion).where(SceneVersion.shot_id == copied["id"])))
            .scalars()
            .all()
        )
        assert len(new_versions) == len(old_versions) == 1
        assert new_versions[0].source == old_versions[0].source
        assert new_versions[0].scene["scene_id"] == copied["id"]

    # 在副本上的修改不会波及原项目。
    first = clone["shots"][0]
    assert (
        await client.patch(f"/api/shots/{first['id']}", json={"title": "只在副本里改"})
    ).status_code == 200
    assert (await client.get(f"/api/projects/{source['id']}")).json()["shots"][0][
        "title"
    ] == source["shots"][0]["title"]

    missing = await client.post("/api/projects/nope/duplicate")
    assert missing.status_code == 404


async def test_subtitle_style_is_project_level_and_copied_with_the_project(
    client: AsyncClient, project: dict
) -> None:
    """字幕样式（PRD §5.7.2）存在项目上：PATCH 规范化存储，复制项目一并带上。"""
    response = await client.patch(
        f"/api/projects/{project['id']}",
        json={
            "subtitle_style": {
                "position": "top",
                "color": "warm",
                "highlightWords": ["梯度", " 梯度 ", ""],
            }
        },
    )
    assert response.status_code == 200, response.text
    # 高亮词去重去空；未设的字段不出现在存储形态里。
    assert response.json()["subtitle_style"] == {
        "position": "top",
        "color": "warm",
        "highlightWords": ["梯度"],
    }

    duplicate = await client.post(f"/api/projects/{project['id']}/duplicate")
    assert duplicate.status_code == 201, duplicate.text
    assert duplicate.json()["subtitle_style"] == response.json()["subtitle_style"]

    invalid = await client.patch(
        f"/api/projects/{project['id']}", json={"subtitle_style": {"color": "黄色"}}
    )
    assert invalid.status_code == 422
    assert invalid.json()["detail"][0]["loc"] == ["body", "subtitle_style", "color"]


async def test_background_music_is_validated_and_copied_with_the_project(
    client: AsyncClient, project: dict, db: AsyncSession
) -> None:
    """背景音乐（PRD §5.7.3）：必须是项目已上传的音频素材；复制项目换成副本自己的对象。"""
    from app.core.media import media_key
    from app.models import Asset

    # 没上传过这个音频：400。
    missing = await client.patch(
        f"/api/projects/{project['id']}", json={"music": {"key": "assets/nowhere/bgm.mp3"}}
    )
    assert missing.status_code == 400
    assert "已上传的音频素材" in missing.json()["detail"]

    # 上传一条音频素材（conftest 的假探测给 12.5 秒时长），再设为背景音乐。
    files = {"file": ("bgm.mp3", b"ID3" + b"\x00" * 64, "audio/mpeg")}
    response = await client.post(f"/api/projects/{project['id']}/assets", files=files)
    assert response.status_code == 201, response.text
    asset = response.json()
    assert asset["kind"] == "audio"

    saved = await client.patch(
        f"/api/projects/{project['id']}",
        json={
            "music": {"key": asset["src"], "volume": 0.3, "fadeIn": 2, "fadeOut": 4, "loop": False}
        },
    )
    assert saved.status_code == 200, saved.text
    # 规范化后的存储形态：camelCase、钳制与缺省值齐全。
    bare_key = media_key(asset["src"])
    assert saved.json()["music"] == {
        "key": bare_key,
        "volume": 0.3,
        "fadeIn": 2.0,
        "fadeOut": 4.0,
        "loop": False,
    }

    duplicate = await client.post(f"/api/projects/{project['id']}/duplicate")
    assert duplicate.status_code == 201, duplicate.text
    copied = duplicate.json()["music"]
    assert copied["volume"] == 0.3
    # key 换成了副本自己的对象（删原项目不会让副本断链）。
    assert copied["key"] != bare_key
    copied_asset = await db.scalar(
        select(Asset).where(Asset.project_id == duplicate.json()["id"], Asset.key == copied["key"])
    )
    assert copied_asset is not None and copied_asset.kind == "audio"

    # 被设为背景音乐的素材不能删（409），解除后再删成功。
    blocked = await client.delete(f"/api/assets/{asset['id']}")
    assert blocked.status_code == 409
    assert "背景音乐" in blocked.json()["detail"]["message"]

    cleared = await client.patch(f"/api/projects/{project['id']}", json={"music": None})
    assert cleared.status_code == 200 and cleared.json()["music"] is None
    removed = await client.delete(f"/api/assets/{asset['id']}")
    assert removed.status_code == 204


async def test_content_templates_flow_into_the_plan(client: AsyncClient, project: dict) -> None:
    """内容模板（PRD §6）：列出内置七种、可另存自定义、建项目带模板时策划按模板结构生成。"""
    listing = await client.get("/api/templates")
    assert listing.status_code == 200
    body = listing.json()
    assert [item["label"] for item in body["builtin"]] == [
        "概念科普",
        "数学推导",
        "算法流程",
        "模型结构",
        "算法对比",
        "代码拆解",
        "实验演示",
    ]
    derivation = next(item for item in body["builtin"] if item["key"] == "derivation")
    assert derivation["structure"] == ["直观问题", "公式", "逐步推导", "结论"]
    assert "前 3 秒" in derivation["hook"] or "直观问题" in derivation["hook"]

    # 建项目时选模板：项目记录 template_key，策划 outline 按模板结构生成（Mock 导演也遵循）。
    created = await client.post(
        "/api/projects",
        json={"name": "GAE 推导", "topic": "GAE", "template_key": "derivation"},
    )
    assert created.status_code == 201, created.text
    templated = created.json()
    assert templated["template_key"] == "derivation"
    planned = await client.post(f"/api/projects/{templated['id']}/plan")
    assert planned.status_code == 200, planned.text
    outline_titles = [item["title"] for item in planned.json()["plan"]["outline"]]
    assert outline_titles == ["直观问题", "公式", "逐步推导", "结论"]

    # 另存为自定义模板：结构取自项目的 outline，hook 取自策划。
    saved = await client.post(
        f"/api/projects/{templated['id']}/save-template", json={"name": "我的推导模板"}
    )
    assert saved.status_code == 201, saved.text
    custom = saved.json()
    assert custom["key"].startswith("custom:")
    assert custom["label"] == "我的推导模板"
    assert custom["structure"] == ["直观问题", "公式", "逐步推导", "结论"]
    assert custom["custom"] is True

    # 自定义模板可用在下一个项目上；不存在的模板 key 生成策划时静默回退（无模板约束）。
    again = await client.post(
        "/api/projects",
        json={"name": "IoU", "topic": "IoU", "template_key": custom["key"]},
    )
    assert again.status_code == 201
    planned2 = await client.post(f"/api/projects/{again.json()['id']}/plan")
    assert planned2.status_code == 200
    assert [item["title"] for item in planned2.json()["plan"]["outline"]] == [
        "直观问题",
        "公式",
        "逐步推导",
        "结论",
    ]

    gone = await client.post(
        "/api/projects", json={"name": "x", "topic": "x", "template_key": "custom:missing"}
    )
    assert gone.status_code == 201 and gone.json()["template_key"] == "custom:missing"
    planned3 = await client.post(f"/api/projects/{gone.json()['id']}/plan")
    assert planned3.status_code == 200

    # 结构不合法（只有一段）时另存被拒。
    bad = await client.post("/api/templates", json={"name": "坏模板", "structure": ["只有一段"]})
    assert bad.status_code == 422

    # 自定义模板可以删除。
    removed = await client.delete(f"/api/templates/{custom['key'].removeprefix('custom:')}")
    assert removed.status_code == 204
    listing2 = (await client.get("/api/templates")).json()
    assert custom["key"] not in [item["key"] for item in listing2["custom"]]
    missing = await client.delete(f"/api/templates/{custom['key'].removeprefix('custom:')}")
    assert missing.status_code == 404


async def test_project_copies_keep_the_template_key(client: AsyncClient, project: dict) -> None:
    created = await client.patch(
        f"/api/projects/{project['id']}", json={"template_key": "comparison"}
    )
    assert created.status_code == 200, created.text
    duplicate = await client.post(f"/api/projects/{project['id']}/duplicate")
    assert duplicate.status_code == 201
    assert duplicate.json()["template_key"] == "comparison"


async def test_publish_assist_validates_export_state_and_copies(
    client: AsyncClient, project: dict, db: AsyncSession
) -> None:
    """发布辅助（PRD §5.8.5）：文案生成与规格检查都要求先导出；文案可编辑并带极限词提醒。

    真实的封面抽帧与 ffprobe 探测不真跑（测试不碰 FFmpeg），由 acceptance 验收。
    """
    from app.models import Project

    # 未导出：三个端点都拒绝。
    cover = await client.post(f"/api/projects/{project['id']}/cover", json={"time": 1})
    assert cover.status_code == 400
    copy = await client.post(f"/api/projects/{project['id']}/publish-copy")
    assert copy.status_code == 400
    spec = await client.get(f"/api/projects/{project['id']}/publish-spec?platform=douyin")
    assert spec.status_code == 400

    # 标记为已导出（不真跑渲染）：文案生成走 Mock 导演，输出确定性结果并带极限词提醒。
    project_row = (
        await db.execute(select(Project).where(Project.id == project["id"]))
    ).scalar_one()
    project_row.status = "exported"
    await db.commit()
    generated = await client.post(f"/api/projects/{project['id']}/publish-copy")
    assert generated.status_code == 200, generated.text
    body = generated.json()
    assert body["publish_copy"]["title"] and body["publish_copy"]["hashtags"]
    assert isinstance(body["publish_copy"]["warnings"], list)

    # 用户编辑保存：标签去 # 去重；极限词再次提醒。
    edited = await client.patch(
        f"/api/projects/{project['id']}",
        json={
            "publish_copy": {
                "title": "全网最好的 GAE 讲解",
                "description": "",
                "hashtags": ["#机器学习", "机器学习", ""],
            }
        },
    )
    assert edited.status_code == 200, edited.text
    stored = edited.json()["publish_copy"]
    assert stored["hashtags"] == ["机器学习"]
    assert "最好" in stored["warnings"]


async def test_render_shot_clip_passes_subtitle_style_and_varies_cache_digest(
    client: AsyncClient, project: dict, db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """单镜渲染带上项目字幕样式（回归：render_shot_clip 缺 subtitleStyle），样式改动换缓存键。

    与整片导出的片段缓存同一口径：字幕样式进内容哈希，改样式 = 重渲染。
    """
    from sqlalchemy import select as sa_select

    from app.models import Shot
    from app.services import projects as projects_service
    from app.services import render as render_service

    # read_shot_audio 会核对对象大小：内存存储里放上配音对象。
    projects_service.get_storage().put_bytes("tts/fake.mp3", b"ID3fake-audio")

    scene = {
        "scene_id": "placeholder",
        "title": "示例",
        "duration": 5,
        "canvas": {"width": 1080, "height": 1920},
        "elements": [
            {
                "id": "title",
                "type": "text",
                "props": {"x": 80, "y": 220, "width": 920, "height": 90, "text": "你好"},
            }
        ],
        "animations": [],
    }
    response = await client.post(
        f"/api/projects/{project['id']}/shots", json={"narration": "一段旁白。"}
    )
    shot_id = response.json()["id"]
    shot_row = (await db.execute(sa_select(Shot).where(Shot.id == shot_id))).scalar_one()
    shot_row.scene = scene
    shot_row.dsl_status = "ok"
    shot_row.audio_key = "tts/fake.mp3"
    await db.commit()

    captured: list[dict] = []

    def fake_render(props, out_path):
        captured.append(dict(props))
        out_path.write_bytes(b"\x00\x00\x00\x18ftypfake")

    monkeypatch.setattr(render_service, "render_scene", fake_render)

    # 没设字幕样式：props 里 subtitleStyle 是 None。
    first = await client.post(f"/api/shots/{shot_id}/render")
    assert first.status_code == 200, first.text
    assert first.json()["cached"] is False
    assert captured[-1]["subtitleStyle"] is None
    plain_digest = first.json()["url"].split("digest=")[1]

    # 同一请求再发一次：命中缓存（digest 相同）。
    again = await client.post(f"/api/shots/{shot_id}/render")
    assert again.json()["cached"] is True
    assert again.json()["url"] == first.json()["url"]

    # 设置字幕样式：新 digest、渲染 props 带样式。
    patched = await client.patch(
        f"/api/projects/{project['id']}",
        json={"subtitle_style": {"position": "top", "color": "accent"}},
    )
    assert patched.status_code == 200, patched.text
    styled = await client.post(f"/api/shots/{shot_id}/render")
    assert styled.status_code == 200, styled.text
    assert styled.json()["cached"] is False
    styled_digest = styled.json()["url"].split("digest=")[1]
    assert styled_digest != plain_digest
    assert captured[-1]["subtitleStyle"] == {"position": "top", "color": "accent"}

    # 词级时间戳变化也换缓存键（渲染 props 里有 narrationCues，回归：digest 漏它）。
    shot_row.narration_cues = [{"start": 0.3, "end": 1.1, "text": "旁白"}]
    await db.commit()
    recued = await client.post(f"/api/shots/{shot_id}/render")
    assert recued.status_code == 200
    assert recued.json()["cached"] is False
    assert recued.json()["url"].split("digest=")[1] != styled_digest
