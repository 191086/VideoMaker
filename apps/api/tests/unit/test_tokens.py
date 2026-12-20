"""设计令牌基线（PRD §7.2）：单一事实来源、解析行为与校验模型的一致性。"""

import re
from typing import get_args

import pytest

from app.core.brief import (
    ASPECT_SIZES,
    DEFAULT_ASPECT_RATIO,
    SUPPORTED_RATIOS,
    guess_aspect_ratio,
    normalize_brief,
)
from app.core.config import get_settings
from app.core.tokens import (
    canvas_sizes,
    color_token_names,
    default_frame_name,
    design_tokens,
    frame_names,
    frame_of_canvas,
    is_color_value,
    palette_names,
    resolve_color,
    resolve_font_size,
    resolve_tokens,
    type_token_names,
)
from app.schemas.scene import DSL_VERSION, Density, MotionType, StylePalette
from app.services import prompts
from app.services.catalog import dsl_reference, frame_guide
from app.services.layouts import lint_layout

WIDE = {"width": 1920, "height": 1080}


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
        "layouts",
        "frames",
    ):
        assert group in tokens, group
    assert tokens["canvas"] == {"width": 1080, "height": 1920}


def test_frames_are_declared_in_the_token_file() -> None:
    """画幅（PRD §5.8.1）：竖屏 9:16 是顶层令牌，横屏 16:9 登记在 frames 里。

    每个画幅都带自己的画布、安全区、分区与布局原型几何，键与顶层一一对应，渲染与物化才不会缺键。
    """
    tokens = design_tokens()
    assert default_frame_name() == "9:16"
    assert frame_names() == ["9:16", "16:9"]
    assert canvas_sizes() == {"9:16": (1080, 1920), "16:9": (1920, 1080)}
    wide = tokens["frames"]["16:9"]
    assert wide["canvas"] == WIDE
    for group in ("safeArea", "zones", "layouts"):
        assert set(wide[group]) == set(tokens[group]), group
        if group == "layouts":
            for name, spec in tokens[group].items():
                assert set(wide[group][name]) == set(spec), (name, spec)
    area = wide["safeArea"]
    assert area["left"] + area["right"] < WIDE["width"]
    assert area["top"] < area["bottom"] < WIDE["height"]
    # 分区在安全区内；字幕区在安全区下方（给字幕留的空）。
    for name, zone in wide["zones"].items():
        assert (
            zone["x"] >= area["left"] and zone["x"] + zone["width"] <= WIDE["width"] - area["right"]
        )
        assert zone["y"] + zone["height"] <= WIDE["height"], name
    assert wide["zones"]["subtitle"]["y"] >= area["bottom"]


def test_resolve_tokens_switches_frame_by_canvas() -> None:
    """给出画布时按画幅切换画布、安全区、分区与原型几何；样式预设照常叠加。"""
    portrait = resolve_tokens(None)
    assert portrait["frame"] == "9:16"
    assert portrait["layouts"] == design_tokens()["layouts"]
    wide = resolve_tokens(None, WIDE)
    assert wide["frame"] == "16:9"
    assert wide["canvas"] == WIDE
    assert wide["safeArea"] == {"left": 96, "right": 96, "top": 48, "bottom": 912}
    assert wide["zones"]["title"] == {"x": 96, "y": 56, "width": 1728, "height": 104}
    assert wide["layouts"] == design_tokens()["frames"]["16:9"]["layouts"]
    assert wide["layouts"]["pipeline"]["direction"] == "right"
    assert portrait["layouts"]["pipeline"]["direction"] == "down"
    # 画幅只换几何：配色与字阶仍由样式预设决定。
    violet = resolve_tokens({"palette": "violet", "fontScale": 1.1}, WIDE)
    assert violet["frame"] == "16:9" and violet["color"]["accent"] == "#A78BFA"
    assert violet["type"] == resolve_tokens({"palette": "violet", "fontScale": 1.1})["type"]
    # 没登记的画布尺寸回退到默认画幅。
    assert frame_of_canvas(None) is None and frame_of_canvas({"width": 1, "height": 1}) is None
    assert frame_of_canvas(WIDE) == "16:9"
    assert resolve_tokens(None, {"width": 1000, "height": 1000})["canvas"] == portrait["canvas"]


def test_aspect_ratios_come_from_the_token_frames() -> None:
    """输出比例就是令牌里的画幅：横屏接上后 16:9 是合法值，不认识的比例回退默认画幅。"""
    assert SUPPORTED_RATIOS == ("9:16", "16:9")
    assert ASPECT_SIZES == canvas_sizes()
    assert normalize_brief({"aspect_ratio": "16:9"})[0]["aspect_ratio"] == "16:9"
    assert normalize_brief({})[0]["aspect_ratio"] == DEFAULT_ASPECT_RATIO == "9:16"
    assert normalize_brief({"aspect_ratio": "4:3"})[0]["aspect_ratio"] == "9:16"
    assert guess_aspect_ratio("做一条横屏讲解视频") == "16:9"
    assert guess_aspect_ratio("讲讲梯度下降") == "9:16"


def test_frame_guide_follows_the_canvas() -> None:
    """给模型的画幅说明按画布生成：竖屏与横屏各说各的，提示词里不再写死竖屏坐标。"""
    portrait = frame_guide()
    assert "画幅 9:16（竖屏）：画布 1080×1920" in portrait
    assert "安全区 x 60~1020、y 140~1480" in portrait
    assert "标题区 x 80~1000、y 200~330" in portrait
    wide = frame_guide(WIDE)
    assert "画幅 16:9（横屏）：画布 1920×1080" in wide
    assert "安全区 x 96~1824、y 48~912" in wide
    assert "标题区 x 96~1824、y 56~160" in wide
    assert "y 912 以下是字幕区" in wide
    for text in (prompts.SCENE_SYSTEM, prompts.EDIT_SYSTEM, prompts.CRITIQUE_SYSTEM):
        assert "payload.frame_guide" in text
        assert "1080×1920" not in text and "x 60~1020" not in text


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


def test_subtitle_style_schema_normalizes_and_rejects_bad_values() -> None:
    """字幕样式（PRD §5.7.2）：缺省与不传一致；颜色必须是令牌名或 #RRGGBB；高亮词去重限量。"""
    from app.schemas.api import SubtitleStyleIn

    # 空样式 = 全缺省，存储形态是空对象（渲染端走与没有样式完全一致的路径）。
    assert SubtitleStyleIn().to_storage() == {}
    styled = SubtitleStyleIn(
        position="top",
        font="serif",
        color="warm",
        size=36,
        strokeColor="#000000",
        strokeWidth=4,
        highlightColor="accent",
        highlightWords=[" 梯度 ", "学习率", "梯度", "", "x" * 40],
        animation="rise",
    )
    assert styled.to_storage() == {
        "position": "top",
        "font": "serif",
        "color": "warm",
        "size": 36,
        "strokeColor": "#000000",
        "strokeWidth": 4,
        "highlightColor": "accent",
        "highlightWords": ["梯度", "学习率", "x" * 20],
        "animation": "rise",
    }
    # 超量的话题不报错，截断到 12 个（与创作要求规范化同一口径：丢掉空项、截断超长内容）。
    clamped = SubtitleStyleIn(highlightWords=[f"词{i}" for i in range(13)])
    assert len(clamped.to_storage()["highlightWords"]) == 12

    with pytest.raises(ValueError):
        SubtitleStyleIn(color="黄色")
    with pytest.raises(ValueError):
        SubtitleStyleIn(strokeColor="rgb(0,0,0)")
    with pytest.raises(ValueError):
        SubtitleStyleIn(position="middle")
    with pytest.raises(ValueError):
        SubtitleStyleIn(size=8)


def test_content_templates_cover_the_prd_list() -> None:
    """内容模板（PRD §6）：七种内置模板齐全，每种带大纲骨架与开场钩子类型。"""
    from app.core.templates import (
        CONTENT_TEMPLATES,
        HOOK_NOTE,
        is_valid_structure,
        template_payload,
        template_reference,
    )

    assert [spec.label for spec in CONTENT_TEMPLATES.values()] == [
        "概念科普",
        "数学推导",
        "算法流程",
        "模型结构",
        "算法对比",
        "代码拆解",
        "实验演示",
    ]
    for spec in CONTENT_TEMPLATES.values():
        assert 2 <= len(spec.structure) <= 8
        assert spec.hook and spec.hint and spec.use
    # 目录文本列出全部模板（提示词由此生成）。
    reference = template_reference()
    for spec in CONTENT_TEMPLATES.values():
        assert spec.label in reference and spec.key in reference
    assert "前 3 秒" in HOOK_NOTE

    # 自定义模板的骨架校验：2~8 段、每段非空且 ≤ 20 字。
    assert is_valid_structure(["问题引入", "原理", "总结"])
    assert not is_valid_structure(["只有一段"])
    assert not is_valid_structure(["第 " + str(i) + " 段" for i in range(9)])
    assert not is_valid_structure(["", "两", "三"])
    assert not is_valid_structure("不是列表")

    # 传给导演的 payload：只带 label / structure / hook / hint。
    payload = template_payload({"label": "数学推导", "structure": ["直观问题", "结论"], "extra": 1})
    assert payload == {
        "label": "数学推导",
        "structure": ["直观问题", "结论"],
        "hook": "",
        "hint": "",
    }
    assert template_payload(None) is None
