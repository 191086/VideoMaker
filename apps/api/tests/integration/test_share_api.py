"""项目分享（PRD 第四阶段）：分享包导出 → 导入 → 新项目完整可用。"""

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession


async def test_share_roundtrip_rebuilds_project_with_scenes(
    client: AsyncClient, storyboarded_project: dict
) -> None:
    pid = storyboarded_project["id"]
    exported = await client.get(f"/api/projects/{pid}/share")
    assert exported.status_code == 200, exported.text
    package = exported.json()
    assert package["kind"] == "videomaker-project"
    assert len(package["shots"]) == len(storyboarded_project["shots"])
    assert package["shots"][0]["scene"] is not None

    imported = await client.post("/api/projects/import", json=package)
    assert imported.status_code == 200, imported.text
    body = imported.json()
    assert body["project_id"] != pid, "导入必须用新 id，不能覆盖原项目"
    assert body["missing_assets"] == []

    reopened = await client.get(f"/api/projects/{body['project_id']}")
    assert reopened.status_code == 200
    detail = reopened.json()
    assert detail["status"] == "storyboarded"
    assert len(detail["shots"]) == len(storyboarded_project["shots"])
    # 场景与原项目一致，只有 scene_id / narration_ref 重绑定到新分镜（副本互不影响）。
    imported_scene = detail["shots"][0]["scene"]
    original_scene = storyboarded_project["shots"][0]["scene"]
    assert imported_scene["scene_id"] == detail["shots"][0]["id"]
    assert imported_scene["narration_ref"] == detail["shots"][0]["id"]
    assert imported_scene["elements"] == original_scene["elements"]
    assert imported_scene["title"] == original_scene["title"]
    assert detail["narrative_pattern"] == storyboarded_project["narrative_pattern"]
    # 项目总时长与原项目一致（场景时长同步过）。
    assert abs(detail["duration"] - storyboarded_project["duration"]) < 0.01


async def test_share_roundtrip_rebuilds_custom_template(
    client: AsyncClient, storyboarded_project: dict
) -> None:
    saved = await client.post(
        f"/api/projects/{storyboarded_project['id']}/save-template", json={"name": "分享用模板"}
    )
    assert saved.status_code in (200, 201), saved.text
    custom_key = saved.json()["key"]
    patched = await client.patch(
        f"/api/projects/{storyboarded_project['id']}", json={"template_key": custom_key}
    )
    assert patched.status_code == 200, patched.text

    exported = await client.get(f"/api/projects/{storyboarded_project['id']}/share")
    package = exported.json()
    assert package["template"] is not None
    assert package["template"]["label"] == "分享用模板"

    imported = await client.post("/api/projects/import", json=package)
    assert imported.status_code == 200
    imported_key = (await client.get(f"/api/projects/{imported.json()['project_id']}")).json()[
        "template_key"
    ]
    assert imported_key.startswith("custom:")
    assert imported_key != custom_key, "自定义模板重建为新 id，不与原项目共享行"


async def test_import_rejects_foreign_payload(client: AsyncClient) -> None:
    response = await client.post(
        "/api/projects/import", json={"version": "1", "kind": "other-tool", "shots": []}
    )
    assert response.status_code == 400
    assert "不是 VideoMaker" in response.json()["detail"]


async def test_share_export_lists_assets_with_aspect_ratio(
    client: AsyncClient, storyboarded_project: dict
) -> None:
    """有素材的项目分享导出不能 500：素材清单带画幅（回归：Asset 没有 aspect_ratio 列）。"""
    from tests.conftest import fake_upload_bytes

    pid = storyboarded_project["id"]
    uploaded = await client.post(
        f"/api/projects/{pid}/assets",
        files={
            "file": ("diagram.png", fake_upload_bytes("diagram.png"), "application/octet-stream")
        },
    )
    assert uploaded.status_code == 201, uploaded.text

    exported = await client.get(f"/api/projects/{pid}/share")
    assert exported.status_code == 200, exported.text
    package = exported.json()
    assert len(package["assets"]) == 1
    asset = package["assets"][0]
    from app.core.media import MEDIA_SCHEME, media_key

    assert asset["key"] == media_key(uploaded.json()["src"])
    assert asset["kind"] == "image"
    assert asset["filename"] == "diagram.png"
    # 假探测的固定尺寸 640×480 → 4:3。
    assert asset["aspect_ratio"] == "4:3"
    assert asset["content_type"]
    assert MEDIA_SCHEME + asset["key"] == uploaded.json()["src"]


async def test_import_rejects_bad_nested_items_without_creating_projects(
    client: AsyncClient, storyboarded_project: dict, db: AsyncSession
) -> None:
    """坏包必须整体拒绝（400 不入库）：shots[i] 与 assets[i] 逐项校验（审查 M6）。"""
    from sqlalchemy import func, select

    from app.models import Project

    pid = storyboarded_project["id"]
    exported = await client.get(f"/api/projects/{pid}/share")
    package = exported.json()

    # 计数走测试自己的 db 会话（测试库事务）：另开 SessionLocal 会用应用缺省 DSN，
    # CI 上没有 DATABASE_URL 时是带密码要求的服务容器，连接直接失败。
    async def project_count() -> int:
        return (await db.scalar(select(func.count(Project.id)))) or 0

    before = await project_count()

    # 场景不合法（未知元素类型 + 缺画布）。
    bad_scene = {
        **package,
        "shots": [{**package["shots"][0], "scene": {"elements": [{"type": "nope"}]}}],
    }
    response = await client.post("/api/projects/import", json=bad_scene)
    assert response.status_code == 400
    assert "scene 不合法" in response.json()["detail"]

    # 字幕条目结构不合法。
    bad_cues = {
        **package,
        "shots": [{**package["shots"][0], "scene": None, "subtitles": [{"start": "x"}]}],
    }
    response = await client.post("/api/projects/import", json=bad_cues)
    assert response.status_code == 400
    assert "subtitles" in response.json()["detail"]

    # 素材条目不合法（kind 不在白名单）。
    bad_asset = {**package, "assets": [{"key": "assets/x.png", "kind": "executable"}]}
    response = await client.post("/api/projects/import", json=bad_asset)
    assert response.status_code == 400
    assert "assets[0].kind" in response.json()["detail"]

    assert await project_count() == before, "校验失败的分镜不能写半个项目进库"


async def test_import_copies_assets_and_rebinds_scene_references(
    client: AsyncClient, storyboarded_project: dict
) -> None:
    """导入项目要建自己的素材行与对象（审查 M7）：删除原项目不能让导入断链。"""
    from app.core.media import MEDIA_SCHEME, media_key
    from tests.conftest import fake_upload_bytes

    pid = storyboarded_project["id"]
    uploaded = await client.post(
        f"/api/projects/{pid}/assets",
        files={
            "file": ("diagram.png", fake_upload_bytes("diagram.png"), "application/octet-stream")
        },
    )
    assert uploaded.status_code == 201, uploaded.text
    old_key = media_key(uploaded.json()["src"])

    # 场景引用这张素材：直接改第一镜的场景元素 src（走编辑保存通道）。
    detail = (await client.get(f"/api/projects/{pid}")).json()
    shot_id = detail["shots"][0]["id"]
    scene = detail["shots"][0]["scene"]
    scene["elements"] = [
        {
            "id": "el-img",
            "type": "image",
            "props": {
                "src": MEDIA_SCHEME + old_key,
                "x": 100,
                "y": 100,
                "width": 400,
                "height": 300,
            },
        },
        *scene["elements"],
    ]
    saved = await client.patch(f"/api/shots/{shot_id}", json={"scene": scene})
    assert saved.status_code in (200, 201), saved.text

    exported = await client.get(f"/api/projects/{pid}/share")
    package = exported.json()
    imported = await client.post("/api/projects/import", json=package)
    assert imported.status_code == 200, imported.text
    body = imported.json()
    new_pid = body["project_id"]
    assert body["missing_assets"] == []

    new_detail = (await client.get(f"/api/projects/{new_pid}")).json()
    new_scene = new_detail["shots"][0]["scene"]
    new_key = media_key(new_scene["elements"][0]["props"]["src"])
    assert new_key != old_key, "导入项目的场景引用自己的对象 key"
    assert new_key.startswith(f"assets/{new_pid}/")
    assert (await client.get(f"/api/media/{new_key}")).status_code == 200

    # 导入项目有自己的素材行（素材页签可见、可管理）。
    new_assets = (await client.get(f"/api/projects/{new_pid}/assets")).json()
    assert len(new_assets) == 1
    assert media_key(new_assets[0]["src"]) == new_key

    # 删除原项目（连带删它的素材对象）：导入项目不受影响。
    deleted = await client.delete(f"/api/projects/{pid}")
    assert deleted.status_code in (200, 204)
    assert (await client.get(f"/api/media/{old_key}")).status_code == 404
    assert (await client.get(f"/api/media/{new_key}")).status_code == 200


async def test_share_roundtrip_allows_empty_narration_shots(
    client: AsyncClient, storyboarded_project: dict
) -> None:
    """纯画面分镜（旁白为空，ShotCreate 同口径）可以分享往返（回归：narration 强制非空）。"""
    pid = storyboarded_project["id"]
    created = await client.post(
        f"/api/projects/{pid}/shots", json={"narration": "", "visual": "纯画面的镜头"}
    )
    assert created.status_code == 201, created.text
    shot_id = created.json()["id"]
    scene = (await client.get(f"/api/projects/{pid}")).json()
    shot = next(s for s in scene["shots"] if s["id"] == shot_id)

    exported = await client.get(f"/api/projects/{pid}/share")
    assert exported.status_code == 200, exported.text
    package = exported.json()

    imported = await client.post("/api/projects/import", json=package)
    assert imported.status_code == 200, imported.text
    detail = (await client.get(f"/api/projects/{imported.json()['project_id']}")).json()
    imported_shot = next(s for s in detail["shots"] if s["order_index"] == shot["order_index"])
    assert imported_shot["narration"] == ""


async def test_import_rejects_malformed_numeric_fields(
    client: AsyncClient, storyboarded_project: dict
) -> None:
    """畸形数值字段统一 400（回归：size={} → TypeError、width="x" → DB DataError）。"""
    pid = storyboarded_project["id"]
    package = (await client.get(f"/api/projects/{pid}/share")).json()

    bad_size = {**package, "assets": [{"key": "assets/a.png", "kind": "image", "size": {}}]}
    response = await client.post("/api/projects/import", json=bad_size)
    assert response.status_code == 400
    assert "assets[0].size 必须是数字" in response.json()["detail"]

    bad_width = {**package, "assets": [{"key": "assets/a.png", "kind": "image", "width": "x"}]}
    response = await client.post("/api/projects/import", json=bad_width)
    assert response.status_code == 400
    assert "assets[0].width 必须是数字" in response.json()["detail"]

    bad_order = {**package, "shots": [{**package["shots"][0], "order_index": "one"}]}
    response = await client.post("/api/projects/import", json=bad_order)
    assert response.status_code == 400
    assert "shots[0].order_index 必须是整数" in response.json()["detail"]

    bad_bool = {**package, "assets": [{"key": "assets/a.png", "kind": "image", "size": True}]}
    response = await client.post("/api/projects/import", json=bad_bool)
    assert response.status_code == 400


async def test_import_copies_thumbnails_and_rebinds_them(
    client: AsyncClient, storyboarded_project: dict
) -> None:
    """缩略图对象一并复制并重绑定（回归：导入素材丢缩略图）。"""
    from tests.conftest import fake_upload_bytes

    pid = storyboarded_project["id"]
    uploaded = await client.post(
        f"/api/projects/{pid}/assets",
        files={
            "file": ("diagram.png", fake_upload_bytes("diagram.png"), "application/octet-stream")
        },
    )
    assert uploaded.status_code == 201, uploaded.text
    assert uploaded.json()["thumb_url"], "上传侧应有缩略图（假实现）"

    package = (await client.get(f"/api/projects/{pid}/share")).json()
    assert package["assets"][0]["thumb_key"]
    imported = await client.post("/api/projects/import", json=package)
    assert imported.status_code == 200, imported.text
    new_pid = imported.json()["project_id"]

    new_assets = (await client.get(f"/api/projects/{new_pid}/assets")).json()
    assert len(new_assets) == 1
    thumb_url = new_assets[0]["thumb_url"]
    assert thumb_url, "导入侧素材行应带缩略图"
    response = await client.get(thumb_url)
    assert response.status_code == 200


async def test_import_compensates_partial_copy_failures(
    client: AsyncClient, storyboarded_project: dict, monkeypatch
) -> None:
    """复制中途失败：已复制到导入项目名下的对象补偿删除，不留半份素材。

    回归：审查探针实测 copies=2、deleted=[]（同步 copy 丢在事件循环里且失败不清理）。
    """
    from app.services import share as share_service
    from tests.conftest import fake_upload_bytes

    pid = storyboarded_project["id"]
    uploaded = await client.post(
        f"/api/projects/{pid}/assets",
        files={
            "file": ("diagram.png", fake_upload_bytes("diagram.png"), "application/octet-stream")
        },
    )
    assert uploaded.status_code == 201, uploaded.text
    package = (await client.get(f"/api/projects/{pid}/share")).json()
    # 两个素材条目引用同一个已登记的 key：第一次复制成功，第二次触发失败。
    second = dict(package["assets"][0], filename="copy.png")
    package = {**package, "assets": [package["assets"][0], second]}

    storage = share_service.get_storage()
    real_copy = storage.copy
    calls = {"n": 0}

    def flaky_copy(source, target):
        calls["n"] += 1
        if calls["n"] >= 2:
            raise RuntimeError("minio exploded")
        return real_copy(source, target)

    monkeypatch.setattr(storage, "copy", flaky_copy)

    # ASGITransport 默认把服务端异常直接抛给客户端：异常向上传播前补偿删除已完成。
    with pytest.raises(RuntimeError, match="minio exploded"):
        await client.post("/api/projects/import", json=package)
    assert calls["n"] >= 2

    # 补偿删除：存储里 assets/ 下只剩原项目的对象，导入项目名下没有残留。
    leftovers = [key for key in storage.objects if key.startswith("assets/")]
    assert leftovers and all(key.startswith(f"assets/{pid}/") for key in leftovers), (
        f"导入项目名下不应残留对象：{leftovers}"
    )
