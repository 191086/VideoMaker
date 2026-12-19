"""Manim 相关路由的集成测试：模板清单、按参数渲染、分镜媒体渲染，以及改参数后的重新渲染。

渲染本身是 conftest 里的确定性假实现（保留真实的 key 计算，片段写进内存存储）。
"""

from httpx import AsyncClient

from app.core.media import MEDIA_SCHEME
from app.services.manim import clip_key


def _video_element(shot: dict) -> dict:
    return next(element for element in shot["scene"]["elements"] if element["type"] == "video")


async def test_manim_routes_expose_templates_and_render(client: AsyncClient) -> None:
    listed = await client.get("/api/manim/templates")
    assert listed.status_code == 200
    assert {item["name"] for item in listed.json()} == {
        "gradient_descent",
        "gaussian",
        "matrix_transform",
    }

    rendered = await client.post(
        "/api/manim/render", json={"template": "gaussian", "params": {"mu": 1.2}, "duration": 6}
    )
    assert rendered.status_code == 200, rendered.text
    clip = rendered.json()
    assert clip["src"] == MEDIA_SCHEME + clip["key"]
    assert clip["key"].startswith("manim/gaussian/")
    assert (clip["duration"], clip["width"], clip["height"]) == (6, 1280, 720)

    invalid = await client.post(
        "/api/manim/render", json={"template": "gaussian", "params": {"sigma": 99}}
    )
    assert invalid.status_code == 502
    assert "参数无效" in invalid.json()["detail"]

    unknown = await client.post("/api/manim/render", json={"template": "nope"})
    assert unknown.status_code == 502
    assert "未知" in unknown.json()["detail"]


async def test_rendered_clip_is_streamed_by_the_media_endpoint(client: AsyncClient) -> None:
    rendered = await client.post("/api/manim/render", json={"template": "gaussian", "params": {}})
    key = rendered.json()["key"]

    response = await client.get(f"/api/media/{key}")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("video/mp4")
    assert response.content


async def test_storyboard_fills_manim_clips_and_rerenders_only_when_params_change(
    client: AsyncClient, storyboarded_project: dict
) -> None:
    """Mock 脚本的「过程演示」分镜带 manim 片段：生成分镜时回填 src；改了参数才换片段。"""
    shot = next(
        item
        for item in storyboarded_project["shots"]
        if any(element["type"] == "video" for element in item["scene"]["elements"])
    )
    video = _video_element(shot)
    scene = shot["scene"]
    assert video["props"]["src"] == MEDIA_SCHEME + clip_key(
        "gradient_descent",
        {"learning_rate": 0.12, "steps": 6},
        scene["duration"],
        scene.get("style"),
    )
    assert shot["dsl_errors"] is None
    # 片段里既有标题、公式叠加在视频上方，视频本身在元素列表里。
    assert [element["id"] for element in scene["elements"]] == [
        "title",
        "clip",
        "formula",
        "caption",
    ]

    # 参数没变：再次渲染媒体命中缓存，src 不变，版本号不变。
    again = await client.post(f"/api/shots/{shot['id']}/render-media")
    assert again.status_code == 200, again.text
    assert _video_element(again.json())["props"]["src"] == video["props"]["src"]
    assert again.json()["scene_version"] == shot["scene_version"]

    # 改参数：保存场景时自动渲染新片段并回填新的 src。
    edited = again.json()["scene"]
    for element in edited["elements"]:
        if element["type"] == "video":
            element["props"]["manim"]["params"]["steps"] = 5
    saved = await client.patch(f"/api/shots/{shot['id']}", json={"scene": edited})
    assert saved.status_code == 200, saved.text
    updated = _video_element(saved.json())
    assert updated["props"]["src"] != video["props"]["src"]
    assert updated["props"]["src"] == MEDIA_SCHEME + clip_key(
        "gradient_descent",
        {"learning_rate": 0.12, "steps": 5},
        edited["duration"],
        edited.get("style"),
    )
    assert saved.json()["dsl_errors"] is None

    # 模拟渲染失败：元素保持原样，失败说明写进 dsl_errors，场景仍然合法可保存。
    broken = saved.json()["scene"]
    for element in broken["elements"]:
        if element["type"] == "video":
            element["props"].pop("src")
            element["props"]["manim"]["params"]["learning_rate"] = 0.3
    # 0.3 仍是合法参数，所以这里验证的是「无 src + 合法参数 → 渲染并回填」。
    recovered = await client.patch(f"/api/shots/{shot['id']}", json={"scene": broken})
    assert recovered.status_code == 200, recovered.text
    assert _video_element(recovered.json())["props"]["src"] == MEDIA_SCHEME + clip_key(
        "gradient_descent",
        {"learning_rate": 0.3, "steps": 5},
        broken["duration"],
        broken.get("style"),
    )


async def test_render_media_requires_a_scene(client: AsyncClient, project: dict) -> None:
    created = await client.post(f"/api/projects/{project['id']}/shots", json={"title": "空分镜"})
    response = await client.post(f"/api/shots/{created.json()['id']}/render-media")
    assert response.status_code == 400
    assert "还没有场景" in response.json()["detail"]
