import math

import pytest

from app.schemas.scene import validate_scene
from app.services.director import Director, _animation_end, _normalize_scene
from app.services.llm.mock import MockLLMClient, build_mock_scene


@pytest.fixture
def director() -> Director:
    return Director(MockLLMClient())


async def test_plan_has_expected_shape(director: Director) -> None:
    plan = await director.plan(topic="梯度下降", audience=None)
    assert plan["title"]
    assert 3 <= len(plan["core_points"]) <= 5
    assert plan["outline"]
    assert plan["target_duration"] == 60


async def test_script_total_duration_is_close_to_target(director: Director) -> None:
    plan = await director.plan(topic="梯度下降", audience=None)
    shots = await director.script(topic="梯度下降", plan=plan, target_duration=60)
    total = sum(shot["duration"] for shot in shots)
    assert 45 <= total <= 75
    assert all(shot["narration"] for shot in shots)


async def test_director_produces_valid_scenes_for_every_variant(director: Director) -> None:
    shots = [
        {
            "id": f"shot_{i}",
            "title": f"镜头 {i}",
            "narration": "旁白",
            "visual": "画面",
            "duration": d,
        }
        for i, d in enumerate([8, 10, 12, 7, 9, 11])
    ]
    for index, shot in enumerate(shots):
        result = await director.scene(
            shot_id=shot["id"],
            shot_title=shot["title"],
            narration=shot["narration"],
            visual=shot["visual"],
            duration=shot["duration"],
            index=index,
            total=len(shots),
            topic="梯度下降",
        )
        assert result.success, result.issues
        assert result.scene["scene_id"] == shot["id"]
        assert result.scene["duration"] >= shot["duration"]
        assert result.scene["canvas"] == {"width": 1080, "height": 1920, "background": "background"}


async def test_edit_keeps_scene_valid(director: Director) -> None:
    shot = {
        "id": "shot_1",
        "title": "梯度下降",
        "narration": "旁白",
        "visual": "画面",
        "duration": 10,
    }
    scene = build_mock_scene(shot, 0)
    for instruction in ["把标题改成红色", "删掉一个元素", "所有内容上移一点"]:
        result = await director.edit_scene(
            scene=scene,
            instruction=instruction,
            shot_id="shot_1",
            shot_title="梯度下降",
            duration=10,
        )
        assert result.success, result.issues
        assert validate_scene(result.scene).success


class _RecordingClient(MockLLMClient):
    """Mock 导演之外，记下每次调用交给模型的 payload。"""

    def __init__(self) -> None:
        super().__init__()
        self.payloads: list[tuple[str, dict]] = []

    async def complete_json(self, *, task: str, system: str, payload: dict, **kwargs) -> dict:
        self.payloads.append((task, payload))
        return await super().complete_json(task=task, system=system, payload=payload, **kwargs)


WIDE = {"width": 1920, "height": 1080}


def _assert_wide_scene(scene: dict) -> None:
    """横屏场景：画布 1920×1080，每个元素（箭头取两端点）都在横屏安全区 x 96~1824、y 48~912 内。"""
    assert scene["canvas"] == {"width": 1920, "height": 1080, "background": "background"}
    for element in scene["elements"]:
        props = element["props"]
        if element["type"] == "arrow":
            xs, ys = (props["x1"], props["x2"]), (props["y1"], props["y2"])
        else:
            xs = (props["x"], props["x"] + props["width"])
            ys = (props["y"], props["y"] + props["height"])
        assert 96 <= min(xs) and max(xs) <= 1824, (element["id"], xs)
        assert 48 <= min(ys) and max(ys) <= 912, (element["id"], ys)


async def test_landscape_project_gets_wide_scenes() -> None:
    """横屏项目（PRD §5.8.1）：交给模型的 payload 带画布与画幅说明，每个镜头都按横屏的几何排。"""
    client = _RecordingClient()
    director = Director(client)
    shots = [
        {
            "id": f"shot_{i}",
            "title": f"镜头 {i}",
            "narration": "旁白",
            "visual": "画面",
            "duration": d,
        }
        for i, d in enumerate([8, 10, 12, 7, 9, 11])
    ]
    for index, shot in enumerate(shots):
        result = await director.scene(
            shot_id=shot["id"],
            shot_title=shot["title"],
            narration=shot["narration"],
            visual=shot["visual"],
            duration=shot["duration"],
            index=index,
            total=len(shots),
            topic="梯度下降",
            components=["video"] if index == 2 else None,
            canvas=WIDE,
        )
        assert result.success, (index, result.issues)
        assert validate_scene(result.scene, lint=True).success
        _assert_wide_scene(result.scene)

    task, payload = client.payloads[0]
    assert task == "scene"
    assert payload["canvas"] == {"width": 1920, "height": 1080, "background": "background"}
    assert "画幅 16:9（横屏）：画布 1920×1080" in payload["frame_guide"]
    # 没给画布的项目仍是默认竖屏。
    portrait = await director.scene(
        shot_id="p",
        shot_title="竖屏",
        narration="旁白",
        visual="画面",
        duration=8,
        index=0,
        total=1,
        topic="梯度下降",
    )
    assert portrait.scene["canvas"]["width"] == 1080
    assert "画幅 9:16（竖屏）" in client.payloads[-1][1]["frame_guide"]


async def test_landscape_manim_clip_sits_beside_the_formula() -> None:
    """横屏的 Manim 片段在左侧（16:9 的 1152×648），标题、公式与说明在它外面。"""
    result = await Director(MockLLMClient()).scene(
        shot_id="clip",
        shot_title="梯度下降",
        narration="旁白",
        visual="画面",
        duration=10,
        index=2,
        total=6,
        topic="梯度下降",
        components=["video"],
        canvas=WIDE,
    )
    assert result.success, result.issues
    _assert_wide_scene(result.scene)
    props = {element["id"]: element["props"] for element in result.scene["elements"]}
    clip = props["clip"]
    assert (clip["x"], clip["y"], clip["width"], clip["height"]) == (96, 180, 1152, 648)
    assert clip["manim"]["template"] == "gradient_descent"
    # 公式与说明在片段右侧，标题在片段上方。
    assert props["formula"]["x"] >= clip["x"] + clip["width"]
    assert props["caption"]["x"] == props["formula"]["x"]
    assert props["title"]["y"] + props["title"]["height"] <= clip["y"]


async def test_edit_keeps_the_wide_canvas() -> None:
    """修改场景不改画幅：AI 修改之后画布与安全区仍是横屏的。"""
    shot = {
        "id": "wide",
        "title": "梯度下降",
        "narration": "旁白",
        "visual": "画面",
        "duration": 10,
    }
    scene = build_mock_scene(shot, 2, canvas=WIDE)
    client = _RecordingClient()
    result = await Director(client).edit_scene(
        scene=scene,
        instruction="加一条折线",
        shot_id="wide",
        shot_title="梯度下降",
        duration=10,
    )
    assert result.success, result.issues
    _assert_wide_scene(result.scene)
    assert "画幅 16:9（横屏）" in client.payloads[0][1]["frame_guide"]
    assert "line_chart" in {element["id"] for element in result.scene["elements"]}


def test_mock_scene_passes_validation_directly() -> None:
    shot = {"id": "s", "title": "t", "narration": "n", "visual": "v", "duration": 10}
    for index in range(3):
        validation = validate_scene(build_mock_scene(shot, index))
        assert validation.success, validation.issue_lines()


def _patch_settings(monkeypatch: pytest.MonkeyPatch, **overrides: object) -> None:
    from types import SimpleNamespace

    import app.services.llm as llm_module
    from app.core.config import get_settings as real_get_settings

    base = real_get_settings()
    fake = SimpleNamespace(**{**base.model_dump(), **overrides})
    monkeypatch.setattr(llm_module, "get_settings", lambda: fake)


def test_resolve_provider_name_follows_config(monkeypatch: pytest.MonkeyPatch) -> None:
    """建项目只解析来源名，不构造真实客户端（那会留下无人关闭的 httpx 连接池）。"""
    import app.services.llm as llm_module

    _patch_settings(monkeypatch, llm_provider="mock", llm_api_key="")
    assert llm_module.resolve_provider_name() == "mock"

    # auto：有 key 走真实供应商，没 key 用 mock。
    _patch_settings(monkeypatch, llm_provider="auto", llm_api_key="")
    assert llm_module.resolve_provider_name() == "mock"
    _patch_settings(monkeypatch, llm_provider="auto", llm_api_key="k")
    assert llm_module.resolve_provider_name() == "openai_compatible"

    _patch_settings(monkeypatch, llm_provider="openai_compatible", llm_api_key="k")
    assert llm_module.resolve_provider_name() == "openai_compatible"


# ---------------------------------------------------------------------------
# 校验修复链的健壮性（审查整改回归）
# ---------------------------------------------------------------------------


class _AlwaysInvalidLLM:
    """永远输出过不了校验的 JSON：用于验证 on_attempt 只在有下一次重试时回调。"""

    provider = "broken"

    async def complete_json(self, *, task, system, payload, temperature=0.4, images=None):
        return {}  # 缺 elements：校验必失败


async def test_on_attempt_only_fires_while_retries_remain() -> None:
    """m1 回归：最后一次校验失败后没有下一次重试，不再回调 on_attempt——
    否则 UI 会显示「第 3/3 次校验重试」但其实不会再重试。"""
    director = Director(_AlwaysInvalidLLM())
    calls: list[int] = []

    result = await director.scene(
        shot_id="shot_1",
        shot_title="标题",
        narration="旁白",
        visual="画面",
        duration=8.0,
        index=0,
        total=1,
        topic="梯度下降",
        on_attempt=calls.append,
    )

    assert not result.success
    assert result.attempts == 3
    assert calls == [1, 2]


def test_animation_end_tolerates_real_llm_output() -> None:
    """M3 回归：真实 LLM 会输出 "5s" / null 这类非法 end。规范化不在这里崩——
    非法值留在场景里，由 validate_scene 报类型错，走校验修复重试。"""
    assert _animation_end("5s") == 0.0
    assert _animation_end(None) == 0.0
    assert _animation_end(2.5) == 2.5

    scene = _normalize_scene(
        {
            "elements": [{"id": "a", "type": "text", "props": {"x": 0, "y": 0, "text": "hi"}}],
            "animations": [{"target": "a", "type": "move", "at": 0, "duration": 1, "end": "abc"}],
        },
        shot_id="shot_1",
        shot_title="标题",
        duration=8.0,
    )
    validation = validate_scene(scene)
    assert not validation.success
    assert any("number" in issue.message for issue in validation.issues)


def test_animation_end_non_finite_values_go_through_validation() -> None:
    """P2-M3 回归：end:"nan"/"inf" 时 float() 不抛但结果非有限——ceil(nan)/ceil(inf)
    会在 duration 换算里炸 ValueError/OverflowError，绕过校验重试链直接 internal_error。
    换算按 0 计、非法原值留给 validate_scene 报类型错；极端有限值（1e308）由上限钳制
    防溢出。三种都必须走校验重试而不是异常。"""
    scene = _normalize_scene(
        {
            "elements": [{"id": "a", "type": "text", "props": {"x": 0, "y": 0, "text": "hi"}}],
            "animations": [{"target": "a", "type": "move", "at": 0, "duration": 1, "end": "nan"}],
        },
        shot_id="shot_1",
        shot_title="标题",
        duration=8.0,
    )
    assert scene["duration"] == 8.0
    assert not validate_scene(scene).success

    for junk in ("inf", "-inf", 1e308, None):
        scene = _normalize_scene(
            {
                "elements": [{"id": "a", "type": "text", "props": {"x": 0, "y": 0, "text": "hi"}}],
                "animations": [
                    {"target": "a", "type": "move", "at": 0, "duration": 1, "end": junk}
                ],
            },
            shot_id="shot_1",
            shot_title="标题",
            duration=8.0,
        )
        assert math.isfinite(scene["duration"])  # 不抛 OverflowError，时长保持有限
        assert not validate_scene(scene).success


def test_animations_null_or_non_list_go_through_validation() -> None:
    """P2-M3 回归：animations 为 null / 非 list 时规范化不再抛 TypeError——按空换算，
    原值留给 validate_scene 报 validation issue 走修复重试。"""
    for junk in (None, "nope", 5, {"target": "a"}):
        scene = _normalize_scene(
            {
                "elements": [{"id": "a", "type": "text", "props": {"x": 0, "y": 0, "text": "hi"}}],
                "animations": junk,
            },
            shot_id="shot_1",
            shot_title="标题",
            duration=8.0,
        )
        assert scene["duration"] == 8.0
        assert not validate_scene(scene).success
