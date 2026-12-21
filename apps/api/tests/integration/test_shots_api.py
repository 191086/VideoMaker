"""分镜相关路由的集成测试：旁白改动让配音失效、Scene 校验与版本记录、时长同步、锁定元素、AI 编辑。

配音相关状态直接写库构造，不调用 edge-tts；AI 编辑走 Mock 导演。
"""

import copy

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import SceneVersion, Shot
from app.services import projects as svc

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


async def _audio_key(db: AsyncSession, shot_id: str) -> str | None:
    """分镜当前指向的音频对象（缓存键）。"""
    shot = (await db.execute(select(Shot).where(Shot.id == shot_id))).scalar_one()
    await db.refresh(shot)
    return shot.audio_key


# 假的 edge-tts：记录每次合成用的发声参数，返回固定的时长与词级时间戳。
@pytest.fixture
def fake_speech(monkeypatch):
    from app.services import tts as tts_service

    calls: list[dict] = []

    async def fake_synthesize(text, voice, out_path, *, rate="+0%", volume="+0%", pitch="+0Hz"):
        calls.append({"text": text, "voice": voice, "rate": rate, "volume": volume, "pitch": pitch})
        out_path.write_bytes(b"ID3fake-audio")
        return tts_service.SpeechResult(
            duration=4.2,
            words=[tts_service.WordCue(start=0.2, end=1.0, text="旁白")],
        )

    monkeypatch.setattr(tts_service, "synthesize_speech", fake_synthesize)
    return calls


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


# ---------------------------------------------------------------------------
# 复制 / 拆分 / 合并 / 单镜重新生成（PRD §5.2.4）
# ---------------------------------------------------------------------------


async def _versions_of(db: AsyncSession, shot_id: str) -> list[tuple]:
    rows = (
        await db.execute(
            select(SceneVersion)
            .where(SceneVersion.shot_id == shot_id)
            .order_by(SceneVersion.version)
        )
    ).scalars()
    return [(row.version, row.source, row.note) for row in rows]


async def test_duplicate_shot_inserts_a_copy_right_after_the_original(
    client: AsyncClient, project: dict, db: AsyncSession
) -> None:
    first = await _add_shot(client, project["id"], title="开场", narration="第一段旁白", duration=6)
    await _add_shot(client, project["id"], title="结尾", narration="第二段旁白")
    scene = {**copy.deepcopy(SCENE), "scene_id": first["id"]}
    first = (
        await client.patch(f"/api/shots/{first['id']}", json={"scene": scene, "transition": "fade"})
    ).json()
    await _give_audio(db, first["id"])

    response = await client.post(f"/api/shots/{first['id']}/duplicate")

    assert response.status_code == 200, response.text
    shots = response.json()["shots"]
    assert [shot["title"] for shot in shots] == ["开场", "开场", "结尾"]
    clone = shots[1]
    assert clone["id"] != first["id"]
    assert clone["narration"] == "第一段旁白"
    assert clone["duration"] == first["duration"] and clone["transition"] == "fade"
    # 场景指向副本自己的 id，之后改副本不会串到原镜头；配音引用同一份。
    assert clone["scene"]["scene_id"] == clone["id"]
    assert clone["scene"]["narration_ref"] == clone["id"]
    assert clone["has_audio"] is True
    # 副本的版本历史从「复制镜头」这一版开始，原镜头的版本不受影响。
    assert clone["scene_version"] == 1
    assert await _versions_of(db, clone["id"]) == [(1, "duplicate", "复制自「开场」")]
    assert shots[0]["scene_version"] == first["scene_version"]
    assert [shot["order_index"] for shot in shots] == [0, 1, 2]


async def test_split_shot_keeps_the_first_part_on_the_original(
    client: AsyncClient, project: dict, db: AsyncSession
) -> None:
    narration = "想象你站在山坡上。你要走到最低点。每一步都朝下坡方向迈。"
    shot = await _add_shot(
        client, project["id"], title="梯度下降", narration=narration, duration=12
    )
    tail = await _add_shot(client, project["id"], title="结尾", narration="结尾旁白。")
    scene = {**copy.deepcopy(SCENE), "scene_id": shot["id"]}
    shot = (
        await client.patch(
            f"/api/shots/{shot['id']}", json={"scene": scene, "key_message": "沿负梯度走"}
        )
    ).json()
    await _give_audio(db, shot["id"])

    response = await client.post(
        f"/api/shots/{shot['id']}/split",
        json={"parts": ["想象你站在山坡上。", "你要走到最低点。每一步都朝下坡方向迈。"]},
    )

    assert response.status_code == 200, response.text
    shots = response.json()["shots"]
    assert [item["narration"] for item in shots] == [
        "想象你站在山坡上。",
        "你要走到最低点。每一步都朝下坡方向迈。",
        "结尾旁白。",
    ]
    assert [item["id"] for item in shots] == [shot["id"], shots[1]["id"], tail["id"]]
    # 第一段留在原镜头上：场景与版本历史保留，旁白变短后配音失效。
    head, rest = shots[0], shots[1]
    assert head["title"] == "梯度下降" and head["scene"]["scene_id"] == shot["id"]
    assert head["has_audio"] is False and head["subtitles"] is None
    # 时长按字数占比分摊：9 字 / 19 字（标点计入）→ 3.86 秒 / 8.14 秒。
    assert (head["duration"], rest["duration"]) == (3.86, 8.14)
    assert await _versions_of(db, shot["id"]) == [
        (1, "user", None),
        (2, "split", "拆分：这一镜保留第 1 段，另分出 1 个镜头"),
    ]
    # 新镜头用旁白的开头当标题，带着原来的知识点，场景待生成、配音待生成。
    assert rest["title"] == "你要走到最低点"
    assert rest["key_message"] == "沿负梯度走" and rest["has_audio"] is False
    assert rest["dsl_status"] == "none" and rest["scene"] is None and rest["layout"] is None


async def test_split_shot_only_repartitions_the_narration(
    client: AsyncClient, project: dict
) -> None:
    shot = await _add_shot(client, project["id"], narration="先给问题。再给解释。")

    # 借拆分改内容、留空段、只给一段都不行。
    response = await client.post(
        f"/api/shots/{shot['id']}/split", json={"parts": ["先给问题。", "换了一套说法。"]}
    )
    assert response.status_code == 400
    assert "必须与原旁白一致" in response.json()["detail"]
    response = await client.post(
        f"/api/shots/{shot['id']}/split", json={"parts": ["先给问题。", " "]}
    )
    assert response.status_code == 400
    assert "不能为空" in response.json()["detail"]
    response = await client.post(f"/api/shots/{shot['id']}/split", json={"parts": ["先给问题。"]})
    assert response.status_code == 422
    assert len((await client.get(f"/api/projects/{project['id']}")).json()["shots"]) == 1


async def test_merge_shots_folds_adjacent_shots_into_the_first_one(
    client: AsyncClient, project: dict, db: AsyncSession
) -> None:
    project_id = project["id"]
    first = await _add_shot(
        client, project_id, title="开场", narration="第一段。", visual="画面一", duration=4
    )
    middle = await _add_shot(
        client, project_id, title="展开", narration="第二段。", visual="画面二", duration=5
    )
    last = await _add_shot(client, project_id, title="结尾", narration="第三段。", duration=3)
    scene = {**copy.deepcopy(SCENE), "scene_id": first["id"]}
    first = (
        await client.patch(
            f"/api/shots/{first['id']}",
            json={
                "scene": scene,
                "key_message": "要点一",
                "transition": "fade",
                "components": ["text"],
            },
        )
    ).json()
    await client.patch(
        f"/api/shots/{middle['id']}",
        json={"key_message": "要点二", "components": ["text", "curve"]},
    )
    await _give_audio(db, first["id"])

    # 只能合并相邻的镜头：隔一个、顺序颠倒、不存在都不行。
    for ids in ([first["id"], last["id"]], [middle["id"], first["id"]], [first["id"], "missing"]):
        response = await client.post(
            f"/api/projects/{project_id}/shots/merge", json={"shot_ids": ids}
        )
        assert response.status_code == 400, ids
    assert len((await client.get(f"/api/projects/{project_id}")).json()["shots"]) == 3

    response = await client.post(
        f"/api/projects/{project_id}/shots/merge", json={"shot_ids": [first["id"], middle["id"]]}
    )

    assert response.status_code == 200, response.text
    shots = response.json()["shots"]
    assert [item["id"] for item in shots] == [first["id"], last["id"]]
    assert [item["order_index"] for item in shots] == [0, 1]
    merged = shots[0]
    # 第一个镜头保留标题、转场与场景；旁白、画面描述、知识点按顺序并进来，动画类型去重。
    assert merged["narration"] == "第一段。\n第二段。"
    assert merged["title"] == "开场" and merged["transition"] == "fade"
    assert merged["visual"] == "画面一\n画面二"
    assert merged["key_message"] == "要点一；要点二"
    assert merged["components"] == ["text", "curve"]
    assert (merged["duration"], merged["scene"]["duration"]) == (9, 9)
    assert merged["scene"]["scene_id"] == first["id"]
    # 旁白变了：配音失效；合并本身记一条版本。
    assert merged["has_audio"] is False
    assert await _versions_of(db, first["id"]) == [
        (1, "user", None),
        (2, "merge", "合并：「展开」"),
    ]


async def test_regenerate_shot_leaves_every_other_shot_untouched(
    client: AsyncClient, project: dict, db: AsyncSession
) -> None:
    project_id = project["id"]
    ids = [
        (
            await _add_shot(
                client, project_id, title=f"分镜 {index}", narration=f"第 {index} 段旁白。"
            )
        )["id"]
        for index in range(3)
    ]
    before = {
        shot["id"]: shot
        for shot in (await client.post(f"/api/projects/{project_id}/storyboard")).json()["shots"]
    }

    response = await client.post(f"/api/shots/{ids[1]}/regenerate")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["dsl_status"] == "ok"
    assert body["scene_version"] == before[ids[1]]["scene_version"] + 1
    assert (await _versions_of(db, ids[1]))[-1] == (2, "ai", "重新生成这一镜")
    after = {
        shot["id"]: shot
        for shot in (await client.get(f"/api/projects/{project_id}")).json()["shots"]
    }
    for shot_id in (ids[0], ids[2]):
        assert after[shot_id] == before[shot_id]
    # 脚本字段不变，只换了场景。
    assert (body["narration"], body["title"]) == ("第 1 段旁白。", "分镜 1")


class _BrokenSceneLLM:
    """永远给不出合法场景的模型：用来检查生成失败时上一版是否保得住。"""

    provider = "stub"

    async def complete_json(self, *, task: str, system: str, payload: dict, **_: object) -> dict:
        return {}


async def test_regenerate_shot_reports_failure_and_keeps_the_previous_scene(
    client: AsyncClient, project: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    project_id = project["id"]
    shot_id = (await _add_shot(client, project_id, narration="一段旁白。"))["id"]
    before = (await client.post(f"/api/projects/{project_id}/storyboard")).json()["shots"][0]
    monkeypatch.setattr(svc, "get_llm", lambda: _BrokenSceneLLM())

    response = await client.post(f"/api/shots/{shot_id}/regenerate")

    assert response.status_code == 422
    assert response.json()["detail"]["message"] == "Scene DSL 校验失败"
    after = (await client.get(f"/api/projects/{project_id}")).json()["shots"][0]
    # 上一版场景与版本号都保住了；错误记在分镜上。
    assert after["scene"] == before["scene"]
    assert after["scene_version"] == before["scene_version"]
    assert after["dsl_status"] == "ok" and after["dsl_errors"]


# ---------------------------------------------------------------------------
# 配音参数（语速与风格预设，PRD §5.7.1）
# ---------------------------------------------------------------------------


async def test_tts_applies_narration_beats_from_the_content_template(
    client: AsyncClient, project: dict, db: AsyncSession, fake_speech
) -> None:
    """叙事留白（PRD §5.7.4）：第一镜按模板 lead_in 补前置静默，词级时间戳跟着平移。"""
    from sqlalchemy import select

    from app.models import Shot

    # 设内容模板（概念科普：lead_in 0.8）。
    await client.patch(f"/api/projects/{project['id']}", json={"template_key": "concept"})
    first = await _add_shot(client, project["id"], narration="开场的第一句旁白。")
    second = await _add_shot(client, project["id"], narration="中间的旁白。")

    response = await client.post(f"/api/projects/{project['id']}/tts", json={})
    assert response.status_code == 200, response.text

    rows = (await db.execute(select(Shot).order_by(Shot.order_index))).scalars().all()
    by_id = {row.id: row for row in rows}
    # 第一镜：音频时长含前置静默（假合成 4.2s + lead_in 0.8s），词级时间戳平移 0.8。
    assert by_id[first["id"]].audio_duration == 4.2 + 0.8
    assert by_id[first["id"]].narration_cues[0]["start"] == 1.0
    # 第二镜是末镜：拿到尾部收束节拍（时长拉长），词级时间戳不前移。
    assert by_id[second["id"]].audio_duration == 4.2 + 0.8
    assert by_id[second["id"]].narration_cues[0]["start"] == 0.2


async def test_tts_applies_style_and_rate_and_persists_them(
    client: AsyncClient, project: dict, fake_speech
) -> None:
    shot = await _add_shot(client, project["id"], narration="一段旁白。")
    response = await client.post(
        f"/api/shots/{shot['id']}/tts", json={"style": "professional", "rate": 10}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    # 显式语速覆盖风格的语速；风格的音量 / 音调仍生效；取值落库。
    assert body["voice_style"] == "professional"
    assert body["voice_rate"] == "+10%"
    assert fake_speech == [
        {
            "text": "一段旁白。",
            "voice": "zh-CN-YunyangNeural",
            "rate": "+10%",
            "volume": "+0%",
            "pitch": "-2Hz",
        }
    ]
    stored = await client.get(f"/api/projects/{project['id']}")
    saved = next(shot for shot in stored.json()["shots"] if shot["id"] == shot["id"])
    assert saved["voice_style"] == "professional" and saved["voice_rate"] == "+10%"
    assert saved["has_audio"] and saved["subtitles"] and saved["narration_cues"]


async def test_tts_without_params_reuses_the_stored_style(
    client: AsyncClient, project: dict, db: AsyncSession, fake_speech
) -> None:
    shot = await _add_shot(client, project["id"], narration="一段旁白。")
    await client.post(f"/api/shots/{shot['id']}/tts", json={"style": "teaching"})
    fake_speech.clear()
    # 重新配音不传参数：沿用上次的风格与音色。
    again = await client.post(f"/api/shots/{shot['id']}/tts", json={})
    assert again.status_code == 200
    assert again.json()["voice"] == "zh-CN-XiaoyiNeural"
    assert again.json()["voice_rate"] == "-4%"
    assert fake_speech[0]["voice"] == "zh-CN-XiaoyiNeural" and fake_speech[0]["rate"] == "-4%"


async def test_tts_audio_cache_key_follows_the_speech_options(
    client: AsyncClient, project: dict, db: AsyncSession, fake_speech, isolated_media
) -> None:
    shot = await _add_shot(client, project["id"], narration="一段旁白。")
    await client.post(f"/api/shots/{shot['id']}/tts", json={"style": "natural"})
    key_a = await _audio_key(db, shot["id"])
    fake_speech.clear()
    # 语速不同 → 缓存键不同（音频内容不同）。
    faster = await client.post(
        f"/api/shots/{shot['id']}/tts", json={"style": "natural", "rate": 20}
    )
    key_b = await _audio_key(db, shot["id"])
    assert key_b != key_a
    assert faster.json()["voice_rate"] == "+20%"
    fake_speech.clear()
    # 参数与上一次相同 → 同一个音频对象（不合成第三份）。
    await client.post(f"/api/shots/{shot['id']}/tts", json={"style": "natural", "rate": 20})
    key_c = await _audio_key(db, shot["id"])
    assert key_c == key_b
    assert len({key_a, key_b, key_c}) == 2
    # 音频对象确实在存储里。
    assert {key_a, key_b} <= set(isolated_media.objects)


async def test_tts_rejects_unknown_style_and_out_of_range_rate(
    client: AsyncClient, project: dict
) -> None:
    shot = await _add_shot(client, project["id"], narration="一段旁白。")
    unknown = await client.post(f"/api/shots/{shot['id']}/tts", json={"style": "whisper"})
    assert unknown.status_code == 400
    assert "不支持的配音风格" in unknown.json()["detail"]
    fast = await client.post(f"/api/shots/{shot['id']}/tts", json={"rate": 80})
    assert fast.status_code == 422
    assert fast.json()["detail"][0]["loc"] == ["body", "rate"]


async def test_project_tts_passes_the_options_to_every_shot(
    client: AsyncClient, project: dict, fake_speech
) -> None:
    await _add_shot(client, project["id"], narration="第一镜。")
    await _add_shot(client, project["id"], narration="第二镜。")
    response = await client.post(f"/api/projects/{project['id']}/tts", json={"style": "energetic"})
    assert response.status_code == 200, response.text
    assert [call["voice"] for call in fake_speech] == ["zh-CN-XiaoyiNeural"] * 2
    assert all(call["rate"] == "+10%" and call["volume"] == "+8%" for call in fake_speech)
    for shot in response.json()["shots"]:
        assert shot["voice_style"] == "energetic" and shot["voice_rate"] == "+10%"


async def test_single_shot_tts_applies_the_same_narration_beats(
    client: AsyncClient, project: dict, db: AsyncSession, fake_speech
) -> None:
    """单镜配音与整片配音同一套节拍（回归：tts_shot 丢 beats / word_offset）。

    同一镜「整片配音」与「单镜重配」的音频时长与字幕时间戳必须一致。
    """
    from sqlalchemy import select

    from app.models import Shot

    await client.patch(f"/api/projects/{project['id']}", json={"template_key": "concept"})
    first = await _add_shot(client, project["id"], narration="开场的第一句旁白。")
    second = await _add_shot(client, project["id"], narration="末镜的旁白。")

    # 先整片配音定基线（第一镜 lead 0.8，末镜 tail 0.8）。
    await client.post(f"/api/projects/{project['id']}/tts", json={})
    rows = (await db.execute(select(Shot).order_by(Shot.order_index))).scalars().all()
    by_id = {row.id: row for row in rows}
    first_duration = by_id[first["id"]].audio_duration
    first_cue_start = by_id[first["id"]].narration_cues[0]["start"]
    last_duration = by_id[second["id"]].audio_duration
    last_cue_start = by_id[second["id"]].narration_cues[0]["start"]

    # 单镜重配第一镜：lead 保留，字幕平移一致。
    response = await client.post(f"/api/shots/{first['id']}/tts", json={})
    assert response.status_code == 200, response.text
    assert response.json()["audio_duration"] == first_duration
    assert response.json()["narration_cues"][0]["start"] == first_cue_start

    # 单镜重配末镜：tail 收束保留，字幕不平移。
    response = await client.post(f"/api/shots/{second['id']}/tts", json={})
    assert response.status_code == 200, response.text
    assert response.json()["audio_duration"] == last_duration
    assert response.json()["narration_cues"][0]["start"] == last_cue_start
