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


# ---------------------------------------------------------------------------
# 版本快照：列表、详情与恢复
# ---------------------------------------------------------------------------


async def _versions(client: AsyncClient, shot_id: str) -> list[dict]:
    response = await client.get(f"/api/shots/{shot_id}/versions")
    assert response.status_code == 200, response.text
    return response.json()


async def test_versions_are_listed_newest_first_with_source_and_note(
    client: AsyncClient, storyboarded_project: dict
) -> None:
    """每次修改都留一条版本：来源、说明与时间可读；列表不带完整场景，详情才带。"""
    shot = storyboarded_project["shots"][0]
    shot_id = shot["id"]

    initial = await _versions(client, shot_id)
    assert [item["version"] for item in initial] == [1]
    assert initial[0]["source"] == "ai"
    assert initial[0]["source_label"] == "AI 生成"
    assert initial[0]["note"] is None
    assert initial[0]["scene"] is None
    # 版本保存了当时的原始 layout：恢复后语义编辑仍然可用。
    assert initial[0]["layout"] == shot["layout"]
    assert initial[0]["element_count"] == len(shot["scene"]["elements"])

    # AI 修改：版本说明里记下这次的指令。
    edited = await client.post(
        f"/api/shots/{shot_id}/ai-edit", json={"instruction": "把标题改成红色"}
    )
    assert edited.status_code == 200, edited.text
    # 手动编辑：保存场景。
    scene = edited.json()["scene"]
    scene["elements"][0]["props"]["text"] = "手动改过的标题"
    assert (await client.patch(f"/api/shots/{shot_id}", json={"scene": scene})).status_code == 200

    versions = await _versions(client, shot_id)
    assert [item["version"] for item in versions] == [3, 2, 1]
    assert [(item["source"], item["source_label"]) for item in versions] == [
        ("user", "手动编辑"),
        ("ai_edit", "AI 修改"),
        ("ai", "AI 生成"),
    ]
    assert versions[1]["note"] == "把标题改成红色"
    assert versions[0]["note"] is None
    # 时间顺序与版本号一致（时间戳允许相同）。
    assert versions[0]["created_at"] >= versions[2]["created_at"]

    detail = await client.get(f"/api/shots/{shot_id}/versions/1")
    assert detail.status_code == 200
    assert detail.json()["scene"] == shot["scene"]
    missing = await client.get(f"/api/shots/{shot_id}/versions/99")
    assert missing.status_code == 404


async def test_ai_edit_that_changes_nothing_records_no_version(
    client: AsyncClient, storyboarded_project: dict
) -> None:
    """AI 原样返回时不多出一条空历史。"""
    shot = storyboarded_project["shots"][1]
    before = len(await _versions(client, shot["id"]))

    response = await client.post(
        f"/api/shots/{shot['id']}/ai-edit", json={"instruction": "保持原样"}
    )

    assert response.status_code == 200, response.text
    assert response.json()["scene_version"] == shot["scene_version"]
    assert len(await _versions(client, shot["id"])) == before


async def test_saving_an_unchanged_scene_records_no_version(
    client: AsyncClient, storyboarded_project: dict
) -> None:
    """工作台的自动保存提交全量字段。只改旁白、或者原样再保存一次场景，都不该多出场景版本。"""
    shot = storyboarded_project["shots"][0]
    shot_id = shot["id"]

    retitled = await client.patch(
        f"/api/shots/{shot_id}", json={"narration": "换了一段旁白", "scene": shot["scene"]}
    )
    assert retitled.status_code == 200, retitled.text
    assert retitled.json()["narration"] == "换了一段旁白"
    assert retitled.json()["scene_version"] == shot["scene_version"]

    same = await client.patch(f"/api/shots/{shot_id}", json={"scene": copy.deepcopy(shot["scene"])})
    assert same.json()["scene_version"] == shot["scene_version"]
    assert len(await _versions(client, shot_id)) == shot["scene_version"]

    # 场景真的变了才记：版本号 +1，来源是手动编辑。
    scene = copy.deepcopy(shot["scene"])
    scene["elements"][0]["props"]["x"] = 7
    changed = await client.patch(f"/api/shots/{shot_id}", json={"scene": scene})
    assert changed.json()["scene_version"] == shot["scene_version"] + 1
    assert (await _versions(client, shot_id))[0]["source"] == "user"


async def test_undo_redo_and_jump_saves_are_labelled_as_history_versions(
    client: AsyncClient, storyboarded_project: dict
) -> None:
    """工作台撤销 / 重做 / 跳转历史后的自动保存带 history_action：版本列表里写明撤销了什么，
    不能混进「手动编辑」里——否则在历史面板里点几下就多出几条来历不明的版本。
    """
    shot = storyboarded_project["shots"][0]
    shot_id = shot["id"]
    original = shot["scene"]
    edited = copy.deepcopy(original)
    edited["elements"][0]["props"]["text"] = "手动改过的标题"

    async def save(scene: dict, **history) -> dict:
        response = await client.patch(f"/api/shots/{shot_id}", json={"scene": scene, **history})
        assert response.status_code == 200, response.text
        return response.json()

    await save(edited)
    await save(original, history_action="undo", history_label="修改标题")
    await save(edited, history_action="redo", history_label="修改标题")
    await save(original, history_action="jump", history_label="回到最初状态")

    versions = await _versions(client, shot_id)
    assert [item["version"] for item in versions] == [5, 4, 3, 2, 1]
    assert [(item["source"], item["source_label"], item["note"]) for item in versions] == [
        ("history", "撤销 / 重做", "回到最初状态"),
        ("history", "撤销 / 重做", "重做：修改标题"),
        ("history", "撤销 / 重做", "撤销：修改标题"),
        ("user", "手动编辑", None),
        ("ai", "AI 生成", None),
    ]
    # 撤销回到的场景与最初那一版逐字节相同。
    assert versions[0]["scene"] is None
    first = await client.get(f"/api/shots/{shot_id}/versions/1")
    detail = await client.get(f"/api/shots/{shot_id}/versions/5")
    assert detail.json()["scene"] == first.json()["scene"]

    # 没带说明的撤销 / 重做也要能读；动作不在枚举里按请求格式错误处理。
    await save(edited)
    await save(original, history_action="undo", history_label="   ")
    assert (await _versions(client, shot_id))[0]["note"] == "撤销"
    rejected = await client.patch(
        f"/api/shots/{shot_id}", json={"scene": edited, "history_action": "time_travel"}
    )
    assert rejected.status_code == 422
    # 被拒绝的请求没有落库：场景与版本号都停在撤销那一版。
    current = (await client.get(f"/api/projects/{storyboarded_project['id']}")).json()
    assert next(s for s in current["shots"] if s["id"] == shot_id)["scene"] == original
    assert (await _versions(client, shot_id))[0]["version"] == 7


async def test_restore_version_brings_back_the_scene_and_layout(
    client: AsyncClient, storyboarded_project: dict
) -> None:
    """恢复到旧版本：场景与原始 layout 一起回来；恢复本身也是一条版本，可以再恢复回去。"""
    shot = storyboarded_project["shots"][2]
    shot_id = shot["id"]
    original_scene, original_layout = shot["scene"], shot["layout"]

    # 连续两次手动修改标题，让当前场景明显不同于 v1。
    async def retitle(marker: str) -> None:
        scene = copy.deepcopy(original_scene)
        scene["elements"][0]["props"]["text"] = marker
        response = await client.patch(f"/api/shots/{shot_id}", json={"scene": scene})
        assert response.status_code == 200, response.text

    await retitle("第二次保存")
    await retitle("第三次保存")
    assert (await _versions(client, shot_id))[0]["version"] == 3

    restored = await client.post(f"/api/shots/{shot_id}/versions/1/restore")
    assert restored.status_code == 200, restored.text
    body = restored.json()
    assert body["scene"] == original_scene
    assert body["layout"] == original_layout
    assert body["dsl_status"] == "ok" and body["dsl_errors"] is None
    assert body["scene_version"] == 4

    versions = await _versions(client, shot_id)
    assert [item["version"] for item in versions] == [4, 3, 2, 1]
    assert versions[0]["source"] == "restore"
    assert versions[0]["source_label"] == "恢复版本"
    assert versions[0]["note"] == "恢复到 v1"

    # 恢复之后可以继续编辑，也能再恢复到恢复之前的版本（撤销这次恢复）。
    await retitle("恢复后又改了一次")
    # retitle 从原始场景出发，所以这次保存相对 v4 改了标题，会再记一条版本（v5）。
    undone = await client.post(f"/api/shots/{shot_id}/versions/3/restore")
    assert undone.status_code == 200, undone.text
    assert undone.json()["scene"]["elements"][0]["props"]["text"] == "第三次保存"

    missing = await client.post(f"/api/shots/{shot_id}/versions/99/restore")
    assert missing.status_code == 404
    assert "该版本不存在" in missing.json()["detail"]
