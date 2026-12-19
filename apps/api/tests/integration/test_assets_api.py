"""素材库路由的集成测试：上传校验、列表与缩略图、设为封面、引用保护、复制与删除项目时的对象处理。

探测与缩略图是 conftest 里的确定性假实现（不真正运行 FFmpeg），对象存储是内存实现。
"""

import copy
from dataclasses import replace

from httpx import AsyncClient

import app.services.assets as assets_service
from app.core.assets import kind_for
from app.core.media import MEDIA_SCHEME, media_key, media_refs
from tests.conftest import MemoryStorage, fake_upload_bytes


async def _upload(client: AsyncClient, project_id: str, filename: str, size: int = 64):
    return await client.post(
        f"/api/projects/{project_id}/assets",
        files={"file": (filename, fake_upload_bytes(filename, size), "application/octet-stream")},
    )


async def _upload_ok(client: AsyncClient, project_id: str, filename: str) -> dict:
    response = await _upload(client, project_id, filename)
    assert response.status_code == 201, response.text
    return response.json()


async def _assets(client: AsyncClient, project_id: str) -> list[dict]:
    response = await client.get(f"/api/projects/{project_id}/assets")
    assert response.status_code == 200, response.text
    return response.json()


async def _project(client: AsyncClient, project_id: str) -> dict:
    response = await client.get(f"/api/projects/{project_id}")
    assert response.status_code == 200, response.text
    return response.json()


def _thumb_key(item: dict) -> str:
    return item["thumb_url"].removeprefix("/api/media/")


def _scene_with_image(src: str) -> dict:
    return {
        "scene_id": "placeholder",
        "title": "示例",
        "duration": 5,
        "canvas": {"width": 1080, "height": 1920},
        "elements": [
            {
                "id": "title",
                "type": "text",
                "props": {"x": 80, "y": 220, "width": 920, "height": 90, "text": "你好"},
            },
            {
                "id": "photo",
                "type": "image",
                "props": {"x": 100, "y": 600, "width": 880, "height": 660, "src": src},
            },
        ],
        "animations": [],
    }


async def _add_shot_with_image(client: AsyncClient, project_id: str, title: str, src: str) -> dict:
    created = await client.post(f"/api/projects/{project_id}/shots", json={"title": title})
    assert created.status_code == 201, created.text
    saved = await client.patch(
        f"/api/shots/{created.json()['id']}", json={"scene": _scene_with_image(src)}
    )
    assert saved.status_code == 200, saved.text
    return saved.json()


# ---------------------------------------------------------------------------
# 上传与列表
# ---------------------------------------------------------------------------


async def test_uploaded_assets_are_listed_with_metadata_and_thumbnails(
    client: AsyncClient, project: dict, isolated_media: MemoryStorage
) -> None:
    assert await _assets(client, project["id"]) == []

    image = await _upload_ok(client, project["id"], "损失 曲线 (1).PNG")
    video = await _upload_ok(client, project["id"], "demo.mp4")
    audio = await _upload_ok(client, project["id"], "讲解.M4A")

    prefix = MEDIA_SCHEME + f"assets/{project['id']}/"
    assert image["kind"] == "image" and image["name"] == "损失 曲线 (1).PNG"
    assert image["src"].startswith(prefix) and image["src"].endswith("_损失_曲线_1.png")
    assert (image["content_type"], image["size"], image["width"], image["height"]) == (
        "image/png",
        64,
        640,
        480,
    )
    assert _thumb_key(image) == media_key(image["src"]).rsplit(".", 1)[0] + "_thumb.jpg"
    assert (video["kind"], video["width"], video["height"], video["duration"]) == (
        "video",
        640,
        480,
        12.5,
    )
    assert _thumb_key(video) == media_key(video["src"]).rsplit(".", 1)[0] + "_thumb.jpg"
    # 音频没有缩略图与宽高，只有时长；后缀保留原样（只规范大小写与 jpeg）。
    assert (audio["kind"], audio["thumb_url"], audio["width"], audio["duration"]) == (
        "audio",
        None,
        None,
        12.5,
    )
    assert audio["src"].endswith("_讲解.m4a") and audio["content_type"] == "audio/mp4"

    assert [item["id"] for item in await _assets(client, project["id"])] == [
        image["id"],
        video["id"],
        audio["id"],
    ]

    # 原文件与缩略图都能经媒体端点取到，内容类型按后缀给出。
    for item, expected in (
        (image, "image/png"),
        (video, "video/mp4"),
        (audio, "audio/mp4"),
    ):
        response = await client.get(f"/api/media/{media_key(item['src'])}")
        assert response.status_code == 200
        assert response.content == fake_upload_bytes(item["name"])
        assert response.headers["content-type"].startswith(expected)
    thumb = await client.get(image["thumb_url"])
    assert thumb.status_code == 200 and thumb.headers["content-type"].startswith("image/jpeg")
    assert set(isolated_media.objects) == {
        media_key(image["src"]),
        media_key(video["src"]),
        media_key(audio["src"]),
        _thumb_key(image),
        _thumb_key(video),
    }

    # 素材属于项目：别的项目看不到。
    other = (await client.post("/api/projects", json={"name": "别的", "topic": "别的事"})).json()
    assert await _assets(client, other["id"]) == []


async def test_upload_rejects_unsupported_mismatched_and_empty_files(
    client: AsyncClient, project: dict, isolated_media: MemoryStorage
) -> None:
    async def rejected(filename: str, data: bytes, status: int, match: str) -> None:
        response = await client.post(
            f"/api/projects/{project['id']}/assets",
            files={"file": (filename, data, "application/octet-stream")},
        )
        assert response.status_code == status, response.text
        assert match in str(response.json()["detail"])
        assert await _assets(client, project["id"]) == []
        assert isolated_media.objects == {}

    await rejected("logo.svg", b"<svg/>", 400, "不支持的素材格式")
    await rejected("setup.exe", b"MZ\x90\x00" + b"\x00" * 10, 400, "不支持的素材格式")
    # 改了后缀的文件：内容不是声明的格式。
    await rejected("photo.png", fake_upload_bytes("a.mp4"), 400, "不是图片")
    await rejected("clip.mp4", fake_upload_bytes("a.png"), 400, "不是视频")
    await rejected("empty.png", b"", 400, "空的")

    missing = await _upload(client, "nope", "a.png")
    assert missing.status_code == 404


async def test_oversized_upload_is_rejected_without_storing_anything(
    client: AsyncClient, project: dict, isolated_media: MemoryStorage, monkeypatch
) -> None:
    small = replace(kind_for("big.mp4"), max_bytes=1024)
    monkeypatch.setattr(assets_service, "kind_for", lambda _filename: small)

    response = await _upload(client, project["id"], "big.mp4", size=4096)

    assert response.status_code == 413, response.text
    assert "视频素材的大小上限" in response.json()["detail"]
    assert isolated_media.objects == {}
    assert await _assets(client, project["id"]) == []


# ---------------------------------------------------------------------------
# 封面
# ---------------------------------------------------------------------------


async def test_an_image_asset_can_become_the_project_cover(
    client: AsyncClient, project: dict
) -> None:
    video = await _upload_ok(client, project["id"], "clip.mp4")
    rejected = await client.post(f"/api/assets/{video['id']}/cover")
    assert rejected.status_code == 400 and "只有图片" in rejected.json()["detail"]

    image = await _upload_ok(client, project["id"], "cover.jpg")
    covered = await client.post(f"/api/assets/{image['id']}/cover")
    assert covered.status_code == 200, covered.text
    # 封面用缩略图：已是卡片尺寸的 JPEG。
    assert covered.json()["cover_url"] == image["thumb_url"]
    assert (await _project(client, project["id"]))["cover_url"] == image["thumb_url"]

    missing = await client.post("/api/assets/nope/cover")
    assert missing.status_code == 404


# ---------------------------------------------------------------------------
# 引用与删除
# ---------------------------------------------------------------------------


async def test_an_asset_still_used_by_a_shot_cannot_be_deleted(
    client: AsyncClient, project: dict, isolated_media: MemoryStorage
) -> None:
    image = await _upload_ok(client, project["id"], "图.png")
    key = media_key(image["src"])
    shot = await _add_shot_with_image(client, project["id"], "过程演示", image["src"])
    assert media_refs(shot["scene"]) == [key]
    assert (await client.post(f"/api/assets/{image['id']}/cover")).status_code == 200

    blocked = await client.delete(f"/api/assets/{image['id']}")
    assert blocked.status_code == 409, blocked.text
    detail = blocked.json()["detail"]
    assert "1 个分镜" in detail["message"] and "过程演示" in detail["message"]
    assert detail["shots"] == [{"id": shot["id"], "title": "过程演示", "order": 0}]
    # 素材、缩略图、封面都还在。
    assert key in isolated_media.objects
    assert [item["id"] for item in await _assets(client, project["id"])] == [image["id"]]
    assert (await _project(client, project["id"]))["cover_url"] == image["thumb_url"]

    # 解除引用后可以删除：记录、原文件、缩略图一起消失；它当过的封面也被清空。
    unreferenced = copy.deepcopy(shot["scene"])
    unreferenced["elements"] = [
        element for element in unreferenced["elements"] if element["id"] != "photo"
    ]
    saved = await client.patch(f"/api/shots/{shot['id']}", json={"scene": unreferenced})
    assert saved.status_code == 200, saved.text
    assert (await client.delete(f"/api/assets/{image['id']}")).status_code == 204
    assert await _assets(client, project["id"]) == []
    assert key not in isolated_media.objects
    assert _thumb_key(image) not in isolated_media.objects
    assert (await _project(client, project["id"]))["cover_url"] is None
    assert (await client.delete(f"/api/assets/{image['id']}")).status_code == 404


# ---------------------------------------------------------------------------
# 复制与删除项目
# ---------------------------------------------------------------------------


async def test_duplicating_a_project_copies_its_assets_and_rewrites_references(
    client: AsyncClient, project: dict, isolated_media: MemoryStorage
) -> None:
    image = await _upload_ok(client, project["id"], "架构图.png")
    video = await _upload_ok(client, project["id"], "推理结果.mov")
    source_by_name = {"架构图.png": image, "推理结果.mov": video}
    assert (await client.post(f"/api/assets/{image['id']}/cover")).status_code == 200
    shot = await _add_shot_with_image(client, project["id"], "过程演示", image["src"])
    # 再留一个带说明的版本：复制时版本历史里的引用与说明都要带上。
    edited = copy.deepcopy(shot["scene"])
    edited["elements"][1]["props"]["x"] = 140
    saved = await client.patch(
        f"/api/shots/{shot['id']}",
        json={"scene": edited, "history_action": "undo", "history_label": "挪动图片"},
    )
    assert saved.status_code == 200, saved.text

    duplicated = await client.post(f"/api/projects/{project['id']}/duplicate")
    assert duplicated.status_code == 201, duplicated.text
    clone = duplicated.json()

    clone_assets = await _assets(client, clone["id"])
    assert [item["name"] for item in clone_assets] == ["架构图.png", "推理结果.mov"]
    clone_by_name = {item["name"]: item for item in clone_assets}
    for name, item in clone_by_name.items():
        # 副本的素材是自己的对象（key 在副本项目目录下），内容与原件相同。
        source = source_by_name[name]
        assert item["src"].startswith(MEDIA_SCHEME + f"assets/{clone['id']}/")
        assert media_key(item["src"]) != media_key(source["src"])
        assert (
            isolated_media.objects[media_key(item["src"])]
            == isolated_media.objects[media_key(source["src"])]
        )
        assert (
            isolated_media.objects[_thumb_key(item)] == isolated_media.objects[_thumb_key(source)]
        )

    # 当前场景、版本历史、封面都指向副本自己的素材。
    clone_image = clone_by_name["架构图.png"]
    clone_shot = clone["shots"][0]
    assert clone_shot["scene"]["elements"][1]["props"]["src"] == clone_image["src"]
    assert clone["cover_url"] == clone_image["thumb_url"]
    versions = (await client.get(f"/api/shots/{clone_shot['id']}/versions")).json()
    # 首次保存的 v1 与带撤销说明的 v2：说明、当时的布局、引用的素材都一起带了过来。
    assert [(item["version"], item["note"]) for item in versions] == [
        (2, "撤销：挪动图片"),
        (1, None),
    ]
    for version in (1, 2):
        detail = (await client.get(f"/api/shots/{clone_shot['id']}/versions/{version}")).json()
        assert detail["scene"]["elements"][1]["props"]["src"] == clone_image["src"]
        assert detail["layout"] == shot["layout"]

    # 原项目不受影响。
    original = await _project(client, project["id"])
    assert original["shots"][0]["scene"]["elements"][1]["props"]["src"] == image["src"]
    assert original["cover_url"] == image["thumb_url"]
    assert len(await _assets(client, project["id"])) == 2

    # 删除原项目会删掉它的素材对象；副本的素材与场景引用不受影响。
    assert (await client.delete(f"/api/projects/{project['id']}")).status_code == 204
    assert media_key(image["src"]) not in isolated_media.objects
    assert media_key(video["src"]) not in isolated_media.objects
    assert isolated_media.exists(media_key(clone_image["src"]))
    assert isolated_media.exists(_thumb_key(clone_image))
    response = await client.get(f"/api/media/{media_key(clone_image['src'])}")
    assert response.status_code == 200
    assert (await _project(client, clone["id"]))["cover_url"] == clone_image["thumb_url"]


async def test_deleting_a_project_removes_its_asset_objects(
    client: AsyncClient, project: dict, isolated_media: MemoryStorage
) -> None:
    image = await _upload_ok(client, project["id"], "a.png")
    audio = await _upload_ok(client, project["id"], "b.mp3")
    keys = {media_key(image["src"]), _thumb_key(image), media_key(audio["src"])}
    assert keys <= set(isolated_media.objects)

    assert (await client.delete(f"/api/projects/{project['id']}")).status_code == 204

    assert isolated_media.objects.keys().isdisjoint(keys)
