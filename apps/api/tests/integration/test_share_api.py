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
    assert detail["shots"][0]["scene"] == storyboarded_project["shots"][0]["scene"]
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
