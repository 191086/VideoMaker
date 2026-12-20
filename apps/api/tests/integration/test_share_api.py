"""项目分享（PRD 第四阶段）：分享包导出 → 导入 → 新项目完整可用。"""

from httpx import AsyncClient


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
    client: AsyncClient, storyboarded_project: dict
) -> None:
    """坏包必须整体拒绝（400 不入库）：shots[i] 与 assets[i] 逐项校验（审查 M6）。"""
    from sqlalchemy import func, select

    from app.models import Project

    pid = storyboarded_project["id"]
    exported = await client.get(f"/api/projects/{pid}/share")
    package = exported.json()

    from app.db.session import SessionLocal

    async def project_count() -> int:
        async with SessionLocal() as session:
            return (await session.scalar(select(func.count(Project.id)))) or 0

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
