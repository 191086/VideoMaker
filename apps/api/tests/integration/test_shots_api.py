"""分镜相关路由的集成测试：旁白改动让配音失效、Scene 校验与版本记录、时长同步、锁定元素、AI 编辑。

配音相关状态直接写库构造，不调用 edge-tts；AI 编辑走 Mock 导演。
"""

import copy

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import SceneVersion, Shot

SCENE = {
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
    "animations": [{"type": "fade_in", "target": "title", "start": 0, "end": 1}],
}


async def _add_shot(client: AsyncClient, project_id: str, **payload) -> dict:
    response = await client.post(f"/api/projects/{project_id}/shots", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


async def _give_audio(db: AsyncSession, shot_id: str) -> None:
    """直接给分镜写上配音元数据，绕过 edge-tts 与 MinIO。"""
    shot = (await db.execute(select(Shot).where(Shot.id == shot_id))).scalar_one()
    shot.audio_key = "tts/fake.mp3"
    shot.audio_duration = 3.2
    shot.voice = "zh-CN-XiaoxiaoNeural"
    shot.subtitles = [{"start": 0.2, "end": 1.0, "text": "原始旁白"}]
    await db.commit()


def _element(scene: dict, element_id: str) -> dict:
    return next(element for element in scene["elements"] if element["id"] == element_id)


# ---------------------------------------------------------------------------
# 更新分镜
# ---------------------------------------------------------------------------


async def test_narration_change_clears_audio_but_unchanged_narration_keeps_it(
    client: AsyncClient, project: dict, db: AsyncSession
) -> None:
    shot = await _add_shot(client, project["id"], narration="原始旁白")
    await _give_audio(db, shot["id"])

    # 自动保存可能发送未变化的全量字段：配音保留
    response = await client.patch(f"/api/shots/{shot['id']}", json={"narration": "原始旁白"})
    assert response.status_code == 200
    assert response.json()["has_audio"] is True
    assert response.json()["subtitles"] == [{"start": 0.2, "end": 1.0, "text": "原始旁白"}]

    # 旁白变了：旧配音与字幕失效
    response = await client.patch(f"/api/shots/{shot['id']}", json={"narration": "新的旁白"})
    body = response.json()
    assert body["narration"] == "新的旁白"
    assert body["has_audio"] is False
    assert body["audio_duration"] is None
    assert body["subtitles"] is None and body["narration_cues"] is None


async def test_update_shot_with_valid_scene_normalizes_defaults_and_records_user_version(
    client: AsyncClient, project: dict, db: AsyncSession
) -> None:
    shot = await _add_shot(client, project["id"])

    response = await client.patch(f"/api/shots/{shot['id']}", json={"scene": SCENE})

    assert response.status_code == 200
    body = response.json()
    assert body["dsl_status"] == "ok" and body["dsl_errors"] is None
    assert body["scene_version"] == 1
    # 服务端补齐默认值后才是落库的 Scene
    assert "dsl_version" in body["scene"]
    assert body["scene"]["canvas"]["background"] == "background"
    assert body["scene"]["animations"][0]["easing"] == "ease_in_out"
    versions = (await db.execute(select(SceneVersion))).scalars()
    assert [(version.version, version.source) for version in versions] == [(1, "user")]


async def test_update_shot_with_invalid_scene_returns_422_and_keeps_previous_state(
    client: AsyncClient, project: dict
) -> None:
    shot = await _add_shot(client, project["id"])
    bad = copy.deepcopy(SCENE)
    bad["elements"][0]["type"] = "hologram"

    response = await client.patch(f"/api/shots/{shot['id']}", json={"scene": bad})

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["message"] == "Scene DSL 校验失败"
    assert detail["issues"][0]["path"] == "elements[0].type"
    current = (await client.get(f"/api/projects/{project['id']}")).json()["shots"][0]
    assert current["scene"] is None and current["scene_version"] == 0


async def test_update_shot_keeps_scene_and_shot_durations_in_sync(
    client: AsyncClient, project: dict
) -> None:
    shot = await _add_shot(client, project["id"], duration=8)

    # 场景比 8 秒的分镜短：场景被拉到分镜时长
    body = (await client.patch(f"/api/shots/{shot['id']}", json={"scene": SCENE})).json()
    assert (body["duration"], body["scene"]["duration"]) == (8, 8)

    # 用户拉长分镜：场景时长跟随
    body = (await client.patch(f"/api/shots/{shot['id']}", json={"duration": 12})).json()
    assert (body["duration"], body["scene"]["duration"]) == (12, 12)

    # 动画结束点晚于分镜时长：两者一起拉到动画终点
    scene = {**body["scene"], "duration": 16}
    scene["animations"] = [{"type": "draw", "target": "title", "start": 1, "end": 15.5}]
    body = (await client.patch(f"/api/shots/{shot['id']}", json={"scene": scene})).json()
    assert (body["duration"], body["scene"]["duration"]) == (15.5, 15.5)


async def test_update_shot_deduplicates_locked_elements(client: AsyncClient, project: dict) -> None:
    shot = await _add_shot(client, project["id"])

    response = await client.patch(
        f"/api/shots/{shot['id']}", json={"locked_elements": ["title", "title", "body"]}
    )

    assert response.status_code == 200
    assert response.json()["locked_elements"] == ["title", "body"]


async def test_delete_shot_reindexes_remaining_shots(client: AsyncClient, project: dict) -> None:
    project_id = project["id"]
    shots = [await _add_shot(client, project_id, title=f"分镜 {index}") for index in range(3)]

    assert (await client.delete(f"/api/shots/{shots[1]['id']}")).status_code == 204

    detail = (await client.get(f"/api/projects/{project_id}")).json()
    assert [shot["id"] for shot in detail["shots"]] == [shots[0]["id"], shots[2]["id"]]
    assert [shot["order_index"] for shot in detail["shots"]] == [0, 1]
    assert (await client.delete(f"/api/shots/{shots[1]['id']}")).status_code == 404


# ---------------------------------------------------------------------------
# AI 编辑 / 优化 / 配音
# ---------------------------------------------------------------------------


async def test_ai_edit_without_scene_returns_400(client: AsyncClient, project: dict) -> None:
    shot = await _add_shot(client, project["id"])

    response = await client.post(f"/api/shots/{shot['id']}/ai-edit", json={"instruction": "改一下"})

    assert response.status_code == 400
    assert "先生成分镜" in response.json()["detail"]


async def test_ai_edit_applies_mock_edit_and_records_ai_edit_version(
    client: AsyncClient, storyboarded_project: dict, db: AsyncSession
) -> None:
    shot = storyboarded_project["shots"][0]

    response = await client.post(
        f"/api/shots/{shot['id']}/ai-edit", json={"instruction": "把标题改成红色"}
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["dsl_status"] == "ok" and body["dsl_errors"] is None
    assert body["scene_version"] == shot["scene_version"] + 1
    assert _element(body["scene"], "title")["props"]["color"] == "#EF4444"
    # 其他元素不受这条指令影响
    assert _element(body["scene"], "headline") == _element(shot["scene"], "headline")
    versions = (
        await db.execute(
            select(SceneVersion)
            .where(SceneVersion.shot_id == shot["id"])
            .order_by(SceneVersion.version)
        )
    ).scalars()
    assert [version.source for version in versions] == ["ai", "ai_edit"]


async def test_ai_edit_keeps_locked_elements_untouched(
    client: AsyncClient, storyboarded_project: dict
) -> None:
    shot = storyboarded_project["shots"][0]
    assert (
        await client.patch(f"/api/shots/{shot['id']}", json={"locked_elements": ["title"]})
    ).status_code == 200

    response = await client.post(
        f"/api/shots/{shot['id']}/ai-edit", json={"instruction": "把标题改成红色"}
    )

    assert response.status_code == 200
    # 锁定元素原样保留：AI 想改的标题颜色没有生效
    assert _element(response.json()["scene"], "title") == _element(shot["scene"], "title")


async def test_ai_refine_without_scene_returns_400(client: AsyncClient, project: dict) -> None:
    shot = await _add_shot(client, project["id"])

    response = await client.post(f"/api/shots/{shot['id']}/ai-refine", json={})

    assert response.status_code == 400
    assert "先生成分镜" in response.json()["detail"]


async def test_shot_audio_without_audio_returns_400(client: AsyncClient, project: dict) -> None:
    shot = await _add_shot(client, project["id"])

    response = await client.get(f"/api/shots/{shot['id']}/audio")

    assert response.status_code == 400
    assert "还没有配音" in response.json()["detail"]
