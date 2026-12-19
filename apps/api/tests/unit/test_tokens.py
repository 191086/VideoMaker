"""设计令牌基线（PRD §7.2）：单一事实来源、解析行为与校验模型的一致性。"""

import re
from typing import get_args

import pytest

from app.core.config import get_settings
from app.core.tokens import (
    color_token_names,
    design_tokens,
    is_color_value,
    palette_names,
    resolve_color,
    resolve_font_size,
    resolve_tokens,
    type_token_names,
)
from app.schemas.scene import DSL_VERSION, Density, MotionType, StylePalette
from app.services.catalog import dsl_reference
from app.services.layouts import lint_layout


def ts_dsl_version() -> str:
    """packages/scene-dsl/src/schema.ts 里声明的 DSL_VERSION。"""
    source = (get_settings().repo_root / "packages/scene-dsl/src/schema.ts").read_text(
        encoding="utf-8"
    )
    match = re.search(r'export const DSL_VERSION = "([^"]+)"', source)
    assert match, "schema.ts 里找不到 DSL_VERSION"
    return match.group(1)


def test_dsl_version_matches_the_typescript_schema() -> None:
    """两侧 DSL 版本必须同步提升：版本号不一致说明有人改了 Schema 却漏了一侧。"""
    assert DSL_VERSION == ts_dsl_version()


def test_tokens_file_is_the_single_source_of_truth() -> None:
    tokens = design_tokens()
    path = get_settings().repo_root / "packages/scene-dsl/tokens/design-tokens.json"
    assert path.is_file()
    # 四类令牌齐全：颜色、文字、空间、动效（PRD §7.2）。
    for group in (
        "canvas",
        "safeArea",
        "color",
        "palettes",
        "font",
        "type",
        "lineHeight",
        "weight",
        "space",
        "radius",
        "stroke",
        "easing",
        "duration",
        "stagger",
    ):
        assert group in tokens, group
    assert tokens["canvas"] == {"width": 1080, "height": 1920}


def test_schema_enums_match_token_file() -> None:
    """palettes / motion / density 的可选值只有令牌文件一个来源，校验模型必须与之一致。"""
    tokens = design_tokens()
    assert set(get_args(StylePalette)) == set(palette_names())
    assert set(get_args(MotionType)) == set(tokens["motion"])
    assert set(get_args(Density)) == set(tokens["density"])
    # 每套配色都覆盖全部强调色角色，解析时不会缺键。
    roles = {"accent", "warm", "blue", "warmLight", "danger", "dangerLight"}
    for palette in palette_names():
        assert set(tokens["palettes"][palette]["colors"]) == roles
        for role, value in tokens["palettes"][palette]["colors"].items():
            assert is_color_value(value), (palette, role, value)


def test_token_values_are_valid_css_inputs() -> None:
    tokens = design_tokens()
    for name in color_token_names():
        assert is_color_value(tokens["color"][name]["value"]), name
    assert set(tokens["weight"].values()) <= {"normal", "medium", "bold"}
    assert set(tokens["easing"].values()) <= {"linear", "ease_in", "ease_out", "ease_in_out"}
    for name in type_token_names():
        assert tokens["type"][name]["value"] > 0, name


def test_color_value_rules() -> None:
    assert is_color_value("accent") and is_color_value("#34D399") and is_color_value("#fff")
    assert is_color_value("none") and is_color_value("transparent")
    assert not is_color_value("Accent") and not is_color_value("red") and not is_color_value("#12")
    assert not is_color_value("rgb(0,0,0)") and not is_color_value("constructor")


def test_resolve_tokens_defaults_and_fallbacks() -> None:
    tokens = resolve_tokens(None)
    assert tokens["palette"] == "emerald"
    assert tokens["color"]["accent"] == "#34D399"
    # 缺省预设等于默认配色 + 不缩放。
    assert tokens == resolve_tokens({"palette": "emerald", "fontScale": 1, "motion": "normal"})
    # 非法配色 / 字号缩放回退到默认值，而不是抛错。
    fallback = resolve_tokens({"palette": "hologram", "fontScale": "x"})
    assert fallback["palette"] == "emerald" and fallback["fontScale"] == 1.0
    assert fallback["type"] == tokens["type"]


def test_resolve_tokens_follows_palette_and_font_scale() -> None:
    tokens = resolve_tokens({"palette": "violet", "fontScale": 1.1})
    assert tokens["color"]["accent"] == "#A78BFA"
    assert tokens["color"]["danger"] == "#FB7185"
    # 静态色不随配色变化。
    assert tokens["color"]["text"] == "#F9FAFB"
    assert tokens["color"]["background"] == "#0E1116"
    # 字阶按字号缩放换算并取整，typeBase 保持未缩放。
    assert tokens["type"]["title"] == 62
    assert tokens["typeBase"]["title"] == 56
    # 取整与 JS 的 Math.round 一致（.5 远离零），两侧物化的字号才相同。
    half = resolve_tokens({"fontScale": 1.15})
    assert half["type"]["callout"] == 39
    assert half["type"]["label"] == 35


def test_resolve_color_and_font_size_pass_through_concrete_values() -> None:
    tokens = resolve_tokens(None)
    assert resolve_color("muted", tokens) == "#94A3B8"
    assert resolve_color("#ABCDEF", tokens) == "#ABCDEF"
    assert resolve_color("none", tokens) == "none"
    assert resolve_color(None, tokens) is None
    assert resolve_font_size("title", tokens) == 56
    assert resolve_font_size(48, tokens) == 48
    assert resolve_font_size("huge", tokens) is None


def test_default_tokens_reproduce_the_legacy_hardcoded_values() -> None:
    """基线不改变既有观感：默认令牌必须等于改造前散落在组件里的色值。"""
    color = resolve_tokens(None)["color"]
    assert color["background"] == "#0E1116"
    assert color["text"] == "#F9FAFB"
    assert color["soft"] == "#E5E7EB"
    assert color["label"] == "#CBD5E1"
    assert color["muted"] == "#94A3B8"
    assert color["panel"] == "#1F2937"
    assert color["inset"] == "#111827"
    assert color["border"] == "#334155"
    assert color["grid"] == "#475569"
    assert color["primary"] == "#3B82F6"
    assert color["accent"] == "#34D399"
    assert color["blue"] == "#60A5FA"
    assert color["warm"] == "#F59E0B"
    assert color["warmLight"] == "#FBBF24"
    assert color["danger"] == "#F87171"
    assert color["dangerLight"] == "#FCA5A5"
    assert color["warmTint"] == "#3A2E12"


def test_lint_resolves_token_references() -> None:
    """lint 面对令牌名也要算出真实字号与对比度。"""
    scene = {
        "scene_id": "s",
        "title": "t",
        "duration": 5,
        "canvas": {"width": 1080, "height": 1920, "background": "background"},
        "elements": [
            {
                "id": "a",
                "type": "text",
                "props": {
                    "x": 80,
                    "y": 220,
                    "width": 920,
                    "height": 90,
                    "text": "你好",
                    "color": "muted",
                    "fontSize": "title",
                },
            }
        ],
        "animations": [],
    }
    assert lint_layout(scene) == []
    # 字号缩放把 tick 档压到最小可读字号以下时，lint 必须报出来。
    scene["style"] = {"fontScale": 0.8}
    scene["elements"][0]["props"]["fontSize"] = "tick"
    issues = lint_layout(scene)
    assert any(i.path == "elements[0].props.fontSize" for i in issues)


def test_dsl_reference_lists_design_tokens() -> None:
    """LLM 目录从令牌文件生成：模型知道该写哪些令牌名。"""
    reference = dsl_reference()
    assert "设计令牌" in reference
    for name in ("accent", "danger", "muted"):
        assert name in reference
    assert "title" in reference and "subtitle" in reference
    assert DSL_VERSION == ts_dsl_version()


@pytest.mark.parametrize("palette", palette_names())
def test_every_palette_is_selectable(palette: str) -> None:
    tokens = resolve_tokens({"palette": palette})
    assert tokens["palette"] == palette
    expected = design_tokens()["palettes"][palette]["colors"]["accent"]
    assert tokens["color"]["accent"] == expected
