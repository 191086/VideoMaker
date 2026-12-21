from app.core.tokens import (
    design_tokens,
    is_color_token,
    is_type_token,
    resolve_color,
    resolve_tokens,
)
from app.schemas.scene import validate_layout, validate_scene
from app.services.layouts import clamp_to_safe_area, lint_layout, materialize_layout
from app.services.llm.mock import _mock_edit, build_mock_scene
from app.services.projects import _apply_locked_elements


def _scene(layout: dict, *, animations: list | None = None, elements: list | None = None) -> dict:
    return {
        "scene_id": "shot_layout",
        "title": "测试标题",
        "duration": 8,
        "canvas": {"width": 1080, "height": 1920, "background": "#0E1116"},
        "elements": elements or [],
        "layout": layout,
        "animations": animations or [],
        "transition": {"type": "fade", "duration": 0.4},
        "narration_ref": "shot_layout",
    }


def _curve_layout() -> dict:
    return {
        "archetype": "curve_annotation",
        "slots": {
            "title": "为什么 loss 降不下去",
            "chart": {
                "points": [{"x": -2, "y": 4}, {"x": 0, "y": 0.4}, {"x": 2, "y": 4}],
                "xMin": -2,
                "xMax": 2,
                "yMin": 0,
                "yMax": 5,
            },
            "annotation": {"at": {"x": 0, "y": 0.4}, "text": "卡住了？"},
        },
    }


def test_hero_statement_materializes_and_drops_layout() -> None:
    scene = _scene(
        {
            "archetype": "hero_statement",
            "slots": {
                "kicker": "核心结论",
                "headline": "梯度下降的本质是往低处走",
                "sub": "沿负梯度更新参数",
            },
        }
    )
    result = validate_scene(scene)
    assert result.success, result.issue_lines()
    materialized = result.scene
    assert materialized is not None
    assert "layout" not in materialized
    ids = [element["id"] for element in materialized["elements"]]
    assert ids == ["title", "kicker", "headline", "rule", "sub"]
    assert materialized["animations"], "layout-only 场景应使用原型默认动画"


def test_layout_title_comes_from_slot_except_hero() -> None:
    """与 TS 侧 layouts.ts 一致：hero_statement 用场景标题，其余原型的标题来自 slots.title。

    回归：此前 Python 侧五个原型都用场景标题，slots.title 校验后被丢弃，
    导致成片与 golden（走 TS 展开）标题不一致。
    """
    slots_by_archetype = {
        "curve_annotation": _curve_layout()["slots"],
        "bar_comparison": {
            "title": "优化器怎么选",
            "chart": {"data": [3.2, 1.4], "labels": ["a", "b"]},
            "annotation": {"index": 0, "text": "最快"},
        },
        "pipeline": {
            "title": "迭代流程",
            "steps": [{"label": "计算梯度"}, {"label": "更新参数"}],
        },
        "token_attention": {
            "title": "注意力",
            "tokens": [{"text": "a"}, {"text": "b"}],
        },
    }
    for archetype, slots in slots_by_archetype.items():
        result = validate_scene(_scene({"archetype": archetype, "slots": slots}))
        assert result.success, (archetype, result.issue_lines())
        title = result.scene["elements"][0]
        assert title["id"] == "title"
        assert title["props"]["text"] == slots["title"], archetype

    hero = _scene({"archetype": "hero_statement", "slots": {"headline": "核心结论"}})
    result = validate_scene(hero)
    assert result.success, result.issue_lines()
    assert result.scene["elements"][0]["props"]["text"] == hero["title"]


def test_default_layout_animations_are_scaled_to_short_duration() -> None:
    scene = _scene(
        {
            "archetype": "hero_statement",
            "slots": {"headline": "短镜头"},
        }
    )
    scene["duration"] = 1.2
    result = validate_scene(scene)
    assert result.success, result.issue_lines()
    assert all(animation["end"] <= 1.2 + 1e-6 for animation in result.scene["animations"])


def test_layout_density_scales_font_sizes() -> None:
    scene = _scene({"archetype": "hero_statement", "slots": {"headline": "密度测试"}})
    scene["layout"]["density"] = "comfortable"
    result = validate_scene(scene)
    assert result.success, result.issue_lines()
    title = next(element for element in result.scene["elements"] if element["id"] == "title")
    assert title["props"]["fontSize"] == round(56 * 1.1)


def test_style_preset_keeps_token_references_and_bakes_scaled_values() -> None:
    """配色以令牌引用保留（渲染时解析）；字号缩放与动效强度在物化时烙入。"""
    scene = _scene(
        {
            "archetype": "hero_statement",
            "slots": {"headline": "样式预设", "sub": "配色与字号跟随项目"},
        }
    )
    scene["style"] = {"palette": "violet", "fontScale": 1.1, "motion": "energetic"}
    result = validate_scene(scene)
    assert result.success, result.issue_lines()
    assert result.scene["style"]["palette"] == "violet"
    elements = {element["id"]: element for element in result.scene["elements"]}
    # 颜色是令牌名，不是烙死的色值：换配色不需要重新物化。
    assert elements["rule"]["props"]["fill"] == "accent"
    assert elements["headline"]["props"]["color"] == "text"
    # 按项目配色解析后才是具体色值。
    tokens = resolve_tokens(result.scene["style"])
    assert resolve_color("accent", tokens) == "#A78BFA"
    # 字号缩放 / 密度不为 1 时物化为具体像素。
    assert elements["headline"]["props"]["fontSize"] == round(88 * 1.1)
    title_fade = next(
        animation for animation in result.scene["animations"] if animation["target"] == "title"
    )
    assert title_fade["end"] == round(0.4 * 0.85, 2)


def test_default_materialization_emits_only_token_references() -> None:
    """默认预设下，所有原型物化出的颜色与字号都是令牌名，没有任何硬编码视觉值。"""
    layouts = [
        {
            "archetype": "hero_statement",
            "slots": {"kicker": "k", "headline": "核心结论", "sub": "s"},
        },
        _curve_layout(),
        {
            "archetype": "bar_comparison",
            "slots": {
                "title": "对比",
                "chart": {"data": [3.2, 1.4], "labels": ["a", "b"]},
                "annotation": {"index": 0, "text": "最快"},
                "formula": "θ ← θ − η·∇J(θ)",
                "caption": "说明",
            },
        },
        {
            "archetype": "pipeline",
            "slots": {"title": "流程", "steps": [{"label": "a"}, {"label": "b"}], "note": "n"},
        },
        {
            "archetype": "token_attention",
            "slots": {
                "title": "注意力",
                "tokens": [{"text": "a", "weight": 0.5}, {"text": "b"}, {"text": "c"}],
                "focus": 1,
                "note": "n",
            },
        },
    ]
    for layout in layouts:
        result = validate_scene(_scene(layout))
        assert result.success, result.issue_lines()
        for element in result.scene["elements"]:
            props = element["props"]
            for key in ("color", "stroke", "fill"):
                value = props.get(key)
                assert value is None or value == "none" or is_color_token(value), (
                    layout["archetype"],
                    element["id"],
                    key,
                    value,
                )
            size = props.get("fontSize")
            assert size is None or is_type_token(size), (layout["archetype"], element["id"], size)
        # 默认动画的时长都落在动效令牌的刻度上。
        durations = {round(a["end"] - a["start"], 2) for a in result.scene["animations"]}
        assert durations <= set(design_tokens()["duration"].values()), (
            layout["archetype"],
            durations,
        )


def test_switching_palette_re_resolves_every_token_reference() -> None:
    """更换设计令牌（配色）后，同一份物化结果解析出的颜色整体切换。"""
    layout = {
        "archetype": "curve_annotation",
        "slots": {
            "title": "损失曲线",
            "chart": {
                "points": [{"x": -2, "y": 4}, {"x": 0, "y": 0.4}, {"x": 2, "y": 4}],
                "xMin": -2,
                "xMax": 2,
                "yMin": 0,
                "yMax": 5,
            },
            "annotation": {"at": {"x": 0, "y": 0.4}, "text": "卡住了？"},
        },
    }
    result = validate_scene(_scene(layout))
    assert result.success, result.issue_lines()
    scene = result.scene

    def resolved(palette: str) -> dict[str, str]:
        tokens = resolve_tokens({**(scene.get("style") or {}), "palette": palette})
        out = {}
        for element in scene["elements"]:
            for key in ("color", "stroke", "fill"):
                value = element["props"].get(key)
                if value and value != "none":
                    out[f"{element['id']}.{key}"] = resolve_color(value, tokens)
        out["canvas.background"] = resolve_color(scene["canvas"]["background"], tokens)
        return out

    emerald, amber = resolved("emerald"), resolved("amber")
    assert emerald["curve.stroke"] == "#34D399" and amber["curve.stroke"] == "#FBBF24"
    # 静态色（背景、文字、面板）不随配色变化。
    assert emerald["canvas.background"] == amber["canvas.background"] == "#0E1116"
    assert emerald["title.color"] == amber["title.color"] == "#F9FAFB"


def test_curve_annotation_places_annotation_near_point() -> None:
    scene = _scene(
        {
            "archetype": "curve_annotation",
            "slots": {
                "title": "为什么 loss 降不下去",
                "chart": {
                    "points": [{"x": -2, "y": 4}, {"x": 0, "y": 0.4}, {"x": 2, "y": 4}],
                    "xMin": -2,
                    "xMax": 2,
                    "yMin": 0,
                    "yMax": 5,
                    "xLabel": "θ",
                    "yLabel": "J(θ)",
                },
                "annotation": {"at": {"x": 0, "y": 0.4}, "text": "卡住了？"},
                "formula": "θ ← θ − η · ∇J(θ)",
                "caption": "学习率太大会震荡",
            },
        }
    )
    result = validate_scene(scene, lint=True)
    assert result.success, result.issue_lines()
    elements = {element["id"]: element for element in result.scene["elements"]}
    assert {
        "title",
        "axes",
        "curve",
        "marker",
        "annotation",
        "annotation_arrow",
        "formula",
        "caption",
    } <= set(elements)
    annotation = elements["annotation"]["props"]
    arrow = elements["annotation_arrow"]["props"]
    marker = elements["marker"]["props"]
    # 注释在数据点上方，箭头从注释底部指向 marker 中心。
    assert annotation["y"] + annotation["height"] <= marker["y"]
    assert arrow["y1"] == annotation["y"] + annotation["height"]
    assert abs(arrow["x2"] - (marker["x"] + 12)) < 0.01


def test_pipeline_builds_vertical_flow() -> None:
    scene = _scene(
        {
            "archetype": "pipeline",
            "slots": {
                "title": "迭代流程",
                "steps": [
                    {"label": "计算梯度", "detail": "∇J(θ)"},
                    {"label": "更新参数", "detail": "θ ← θ − η∇J(θ)"},
                    {"label": "判断收敛"},
                ],
                "note": "循环直到收敛",
            },
        }
    )
    result = validate_scene(scene, lint=True)
    assert result.success, result.issue_lines()
    flow = next(e for e in result.scene["elements"] if e["id"] == "flow")
    assert len(flow["props"]["nodes"]) == 3
    assert [edge["from"] for edge in flow["props"]["edges"]] == ["step_1", "step_2"]


def test_bar_comparison_builds_chart_and_annotation() -> None:
    scene = _scene(
        {
            "archetype": "bar_comparison",
            "slots": {
                "title": "优化器怎么选",
                "chart": {
                    "data": [3.2, 2.1, 1.4, 0.9],
                    "labels": ["SGD", "Momentum", "RMSProp", "Adam"],
                },
                "annotation": {"index": 3, "text": "Adam 收敛最快"},
                "formula": "θ ← θ − η · ∇J(θ)",
                "caption": "不同优化器的收敛速度对比",
            },
        }
    )
    result = validate_scene(scene, lint=True)
    assert result.success, result.issue_lines()
    elements = {element["id"]: element for element in result.scene["elements"]}
    assert elements["chart"]["type"] == "bar_chart"
    assert {
        "title",
        "chart",
        "marker",
        "annotation",
        "annotation_arrow",
        "formula",
        "caption",
    } <= set(elements)
    annotation = elements["annotation"]["props"]
    marker = elements["marker"]["props"]
    # 注释卡片在柱子顶部上方，箭头指向 marker。
    assert annotation["y"] + annotation["height"] <= marker["y"]


def test_token_attention_builds_chips_and_arcs() -> None:
    scene = _scene(
        {
            "archetype": "token_attention",
            "slots": {
                "title": "注意力",
                "tokens": [
                    {"text": "梯度", "weight": 0.9},
                    {"text": "学习率", "weight": 0.6},
                    {"text": "损失", "weight": 0.4},
                ],
                "focus": 0,
                "note": "权重决定贡献",
            },
        }
    )
    result = validate_scene(scene, lint=True)
    assert result.success, result.issue_lines()
    ids = [element["id"] for element in result.scene["elements"]]
    assert ids[:1] == ["title"]
    assert "token_1" in ids and "token_2" in ids and "token_3" in ids
    assert "focus" in ids
    # focus=0 时只为其余两个 token 生成注意力弧线。
    assert "attn_2" in ids and "attn_3" in ids and "attn_1" not in ids


def test_token_attention_rejects_out_of_range_focus() -> None:
    scene = _scene(
        {
            "archetype": "token_attention",
            "slots": {
                "title": "注意力",
                "tokens": [{"text": "a"}, {"text": "b"}],
                "focus": 2,
            },
        }
    )
    result = validate_scene(scene)
    assert not result.success
    assert any("focus" in issue.message for issue in result.issues)


def test_layout_lint_reports_out_of_bounds_and_overlap() -> None:
    scene = {
        "scene_id": "shot_bad",
        "title": "坏布局",
        "duration": 5,
        "canvas": {"width": 1080, "height": 1920, "background": "#0E1116"},
        "elements": [
            {
                "id": "title",
                "type": "text",
                "props": {"x": 80, "y": 220, "width": 920, "height": 90, "text": "标题"},
            },
            {
                "id": "bad",
                "type": "text",
                "props": {"x": 900, "y": 1500, "width": 400, "height": 200, "text": "越界"},
            },
            {
                "id": "overlap",
                "type": "text",
                "props": {"x": 100, "y": 230, "width": 300, "height": 80, "text": "重叠"},
            },
        ],
        "animations": [],
        "transition": {"type": "none", "duration": 0},
    }
    issues = lint_layout(scene)
    paths = {issue.path for issue in issues}
    assert "elements[1].props" in paths
    assert "elements[2].props" in paths


def test_validate_scene_lint_is_opt_in_and_clamps_when_off() -> None:
    scene = {
        "scene_id": "shot_bounds",
        "title": "越界",
        "duration": 5,
        "canvas": {"width": 1080, "height": 1920, "background": "#0E1116"},
        "elements": [
            {
                "id": "title",
                "type": "text",
                "props": {"x": -200, "y": 1800, "width": 920, "height": 90, "text": "标题"},
            }
        ],
        "animations": [],
        "transition": {"type": "none", "duration": 0},
    }
    strict = validate_scene(scene, lint=True)
    assert not strict.success
    # 报错里带上允许范围，LLM 修复回路才能据此算出可行的位置。
    assert any(
        "越出安全区" in issue.message and "y 140~1480" in issue.message for issue in strict.issues
    )

    lenient = validate_scene(scene)
    assert lenient.success, lenient.issue_lines()
    props = lenient.scene["elements"][0]["props"]
    assert props["x"] >= 60 and props["y"] >= 140


def test_clamp_to_safe_area_pulls_elements_back() -> None:
    scene = {
        "elements": [
            {
                "id": "a",
                "type": "text",
                "props": {"x": -100, "y": 1800, "width": 500, "height": 200},
            },
            {
                "id": "b",
                "type": "arrow",
                "props": {"x": -50, "y": -50, "x1": -50, "y1": -50, "x2": 1200, "y2": 2000},
            },
        ]
    }
    clamped = clamp_to_safe_area(scene)
    a = clamped["elements"][0]["props"]
    b = clamped["elements"][1]["props"]
    assert a["x"] >= 60 and a["y"] >= 140
    assert a["x"] + a["width"] <= 1020 and a["y"] + a["height"] <= 1480
    assert 60 <= b["x1"] <= 1020 and 60 <= b["x2"] <= 1020
    assert 140 <= b["y1"] <= 1480 and 140 <= b["y2"] <= 1480


_WIDE = {"width": 1920, "height": 1080, "background": "#0E1116"}


def _wide_scene(layout: dict) -> dict:
    return {**_scene(layout), "canvas": dict(_WIDE)}


def _assert_inside_safe_area(scene: dict, tokens: dict) -> None:
    """每个元素（箭头取两端点）都落在给定画幅的安全区里。"""
    area = tokens["safeArea"]
    left, top = area["left"], area["top"]
    right = tokens["canvas"]["width"] - area["right"]
    bottom = area["bottom"]
    for element in scene["elements"]:
        props = element["props"]
        if element["type"] == "arrow":
            xs, ys = (props["x1"], props["x2"]), (props["y1"], props["y2"])
        else:
            xs = (props["x"], props["x"] + props["width"])
            ys = (props["y"], props["y"] + props["height"])
        assert left <= min(xs) and max(xs) <= right, element["id"]
        assert top <= min(ys) and max(ys) <= bottom, element["id"]


def test_landscape_layouts_stay_inside_the_wide_safe_area() -> None:
    """横屏（PRD §5.8.1）：原型几何随画幅取自 frames["16:9"]。

    五个原型都落在横屏安全区内、过得了 lint。
    """
    wide = resolve_tokens(None, {"width": 1920, "height": 1080})
    layouts = {
        "hero_statement": {
            "kicker": "核心结论",
            "headline": "梯度下降的本质，是沿损失曲面往低处走",
            "sub": "每一步都沿着负梯度方向更新参数，直到损失不再明显下降。",
        },
        "curve_annotation": {
            **_curve_layout()["slots"],
            "formula": "\\theta \\leftarrow \\theta - \\eta \\nabla J(\\theta)",
            "caption": "学习率太大，会在谷底来回震荡",
        },
        "bar_comparison": {
            "title": "优化器怎么选",
            "chart": {
                "data": [3.2, 2.1, 1.4, 0.9],
                "labels": ["SGD", "Momentum", "RMSProp", "Adam"],
            },
            "annotation": {"index": 3, "text": "Adam 收敛最快"},
            "formula": "\\theta \\leftarrow \\theta - \\eta \\nabla J(\\theta)",
            "caption": "不同优化器的收敛速度对比",
        },
        "pipeline": {
            "title": "迭代流程",
            "steps": [
                {"label": "计算梯度", "detail": "∇J(θ)"},
                {"label": "更新参数", "detail": "θ ← θ − η∇J(θ)"},
                {"label": "判断收敛", "detail": "否则继续迭代"},
            ],
            "note": "循环直到收敛",
        },
        "token_attention": {
            "title": "注意力",
            "tokens": [
                {"text": "梯度", "weight": 0.9},
                {"text": "学习率", "weight": 0.6},
                {"text": "损失", "weight": 0.4},
                {"text": "参数", "weight": 0.3},
            ],
            "focus": 0,
            "note": "权重决定贡献",
        },
    }
    for archetype, slots in layouts.items():
        result = validate_scene(_wide_scene({"archetype": archetype, "slots": slots}), lint=True)
        assert result.success, (archetype, result.issue_lines())
        _assert_inside_safe_area(result.scene, wide)
    # 图表占左侧，公式与说明排在右侧（而不是叠在图上）。
    scene = validate_scene(
        _wide_scene({"archetype": "bar_comparison", "slots": layouts["bar_comparison"]})
    ).scene
    elements = {element["id"]: element["props"] for element in scene["elements"]}
    assert elements["chart"]["x"] + elements["chart"]["width"] <= elements["formula"]["x"]
    assert elements["formula"]["x"] == elements["caption"]["x"] == 1320
    assert elements["caption"]["y"] >= elements["formula"]["y"] + elements["formula"]["height"]


def test_landscape_pipeline_flows_left_to_right() -> None:
    """横屏的流程图从左到右排开：节点等高、横向铺满；竖屏仍是自上而下。"""
    slots = {
        "title": "迭代流程",
        "steps": [{"label": "计算梯度"}, {"label": "更新参数"}, {"label": "判断收敛"}],
        "note": "循环直到收敛",
    }
    result = validate_scene(_wide_scene({"archetype": "pipeline", "slots": slots}), lint=True)
    assert result.success, result.issue_lines()
    flow = next(e for e in result.scene["elements"] if e["id"] == "flow")["props"]
    assert flow["direction"] == "right"
    nodes = flow["nodes"]
    assert [node["x"] for node in nodes] == sorted(node["x"] for node in nodes)
    assert len({node["y"] for node in nodes}) == 1
    assert {node["width"] for node in nodes} == {480}
    assert {node["height"] for node in nodes} == {150}
    assert nodes[0]["x"] >= 0 and nodes[-1]["x"] + nodes[-1]["width"] <= flow["width"]
    note = next(e for e in result.scene["elements"] if e["id"] == "note")["props"]
    assert note["y"] >= flow["y"] + flow["height"]

    portrait = validate_scene(_scene({"archetype": "pipeline", "slots": slots}), lint=True)
    assert portrait.success, portrait.issue_lines()
    vertical = next(e for e in portrait.scene["elements"] if e["id"] == "flow")["props"]
    assert vertical["direction"] == "down"
    assert {(node["x"], node["width"]) for node in vertical["nodes"]} == {(80, 680)}
    assert [node["y"] for node in vertical["nodes"]] == sorted(
        node["y"] for node in vertical["nodes"]
    )


def test_token_attention_columns_follow_the_frame() -> None:
    """每行放几列随画幅走：竖屏 8 个 token 折成两行（最多 4 列），横屏一行排开并按剩余空间收窄。

    横屏一行排满时还要给焦点描边（比 chip 外扩 8px）留出位置：整排连同描边落在安全区内。
    """
    slots = {
        "title": "注意力",
        "tokens": [{"text": f"token{i}"} for i in range(8)],
        "focus": 0,
    }

    def chips(result) -> list[dict]:
        by_id = {
            e["id"]: e["props"] for e in result.scene["elements"] if e["id"].startswith("token_")
        }
        return [by_id[f"token_{i}"] for i in range(1, 9)]

    portrait = validate_scene(_scene({"archetype": "token_attention", "slots": slots}), lint=True)
    assert portrait.success, portrait.issue_lines()
    stacked = chips(portrait)
    assert len({chip["y"] for chip in stacked}) == 2
    assert {chip["width"] for chip in stacked} == {212}

    wide = validate_scene(_wide_scene({"archetype": "token_attention", "slots": slots}), lint=True)
    assert wide.success, wide.issue_lines()
    row = chips(wide)
    assert len({chip["y"] for chip in row}) == 1
    assert [chip["x"] for chip in row] == sorted(chip["x"] for chip in row)
    assert {chip["width"] for chip in row} == {193}
    focus = next(e for e in wide.scene["elements"] if e["id"] == "focus")["props"]
    assert focus["x"] == 96
    assert row[0]["x"] - 8 == focus["x"]


def test_clamp_and_lint_follow_the_scene_canvas() -> None:
    """安全区按场景自己的画布取：横屏场景用横屏的安全区，不再默认竖屏。"""
    clamped = clamp_to_safe_area(
        {
            "canvas": dict(_WIDE),
            "elements": [
                {
                    "id": "a",
                    "type": "text",
                    "props": {"x": 1700, "y": 1000, "width": 500, "height": 200},
                }
            ],
        }
    )
    # 右下角越界的元素被拉回右下边界（不是推到左上角）。
    a = clamped["elements"][0]["props"]
    assert a["x"] + a["width"] == 1824 and a["y"] + a["height"] == 912
    # 竖屏里合法的标题位置，在横屏里越出了左边距：lint 报的是横屏的安全区。
    scene = {
        "canvas": dict(_WIDE),
        "elements": [
            {
                "id": "a",
                "type": "text",
                "props": {"x": 80, "y": 220, "width": 920, "height": 90, "text": "你好"},
            }
        ],
    }
    issues = lint_layout(scene)
    assert len(issues) == 1
    assert issues[0].path == "elements[0].props"
    assert "安全区为 x 96~1824、y 48~912" in issues[0].message


def test_materialize_layout_rejects_unknown_archetype() -> None:
    import pytest

    with pytest.raises(ValueError):
        materialize_layout({"archetype": "hologram", "slots": {}}, scene_title="x")


def test_validate_layout_normalizes_and_rejects_bad_focus() -> None:
    good = validate_layout(
        {
            "archetype": "hero_statement",
            "slots": {"headline": "你好"},
        }
    )
    assert good.success, good.issue_lines()
    assert good.scene["density"] == "normal"

    bad = validate_layout(
        {
            "archetype": "token_attention",
            "slots": {"title": "T", "tokens": [{"text": "a"}, {"text": "b"}], "focus": 2},
        }
    )
    assert not bad.success
    assert any("focus" in issue.message for issue in bad.issues)


def test_apply_locked_elements_preserves_locked_elements_and_animations() -> None:
    old_scene = {
        "elements": [
            {"id": "title", "type": "text", "props": {"text": "旧标题"}},
            {"id": "body", "type": "text", "props": {"text": "旧正文"}},
        ],
        "animations": [
            {"type": "fade_in", "target": "title", "start": 0, "end": 1},
            {"type": "fade_in", "target": "body", "start": 0, "end": 1},
        ],
    }
    new_scene = {
        "elements": [
            {"id": "title", "type": "text", "props": {"text": "AI 改了标题"}},
            {"id": "extra", "type": "text", "props": {"text": "新增"}},
        ],
        "animations": [
            {"type": "fade_in", "target": "title", "start": 2, "end": 3},
            {"type": "fade_in", "target": "extra", "start": 0, "end": 1},
        ],
    }
    merged = _apply_locked_elements(old_scene, new_scene, {"title", "body"})
    by_id = {element["id"]: element for element in merged["elements"]}
    assert by_id["title"]["props"]["text"] == "旧标题"
    assert by_id["body"]["props"]["text"] == "旧正文"
    assert by_id["extra"]["props"]["text"] == "新增"
    targets = {animation["target"] for animation in merged["animations"]}
    assert targets == {"title", "body", "extra"}
    # 锁定元素的动画必须来自旧场景。
    title_anim = next(a for a in merged["animations"] if a["target"] == "title")
    assert title_anim == {"type": "fade_in", "target": "title", "start": 0, "end": 1}


def test_layout_title_fits_the_title_zone() -> None:
    """标题区只有 130px 高：放不下的标题退到小一档的字阶、盒子长高；极长的按容量截断。

    回归：此前标题盒子固定 90px 高，稍长的标题折成两行就被布局检查判为「文本高度超过容器」，
    模型产出的场景白白重试。取值与 TS 侧 fitTitle 逐项对齐（apps/web 的预览走那一份）。
    """
    slots_by_archetype = {
        "curve_annotation": _curve_layout()["slots"],
        "bar_comparison": {
            "title": "优化器怎么选",
            "chart": {"data": [3.2, 1.4], "labels": ["a", "b"]},
            "annotation": {"index": 0, "text": "最快"},
        },
        "pipeline": {
            "title": "迭代流程",
            "steps": [{"label": "计算梯度"}, {"label": "更新参数"}],
        },
        "token_attention": {
            "title": "注意力",
            "tokens": [{"text": "a"}, {"text": "b"}],
        },
    }

    def title_of(archetype: str, text: str) -> dict:
        layout = {"archetype": archetype, "slots": {**slots_by_archetype[archetype], "title": text}}
        result = validate_scene(_scene(layout), lint=True)
        assert result.success, (archetype, text, result.issue_lines())
        return result.scene["elements"][0]["props"]

    # 短标题：几何与之前完全一样。
    short = title_of("curve_annotation", "梯度下降")
    assert (short["y"], short["height"], short["fontSize"]) == (220, 90, "title")

    # 18 个字在 title 字号下折成两行放不下：退到 subtitle，一行放得下，几何不变。
    medium = title_of("curve_annotation", "想象你站在山坡上，蒙着眼（改过标题）")
    assert (medium["y"], medium["height"], medium["fontSize"]) == (220, 90, "subtitle")

    # 22 个字在 subtitle 下折成两行：盒子长到 112，在标题区内居中，不压到从 360 开始的内容区。
    long_title = "从零开始讲解广义优势估计的数学推导与计算过程"
    two_lines = title_of("curve_annotation", long_title)
    assert (two_lines["y"], two_lines["height"], two_lines["fontSize"]) == (209, 112, "subtitle")
    assert two_lines["y"] + two_lines["height"] <= 330

    # 每个原型都过得了带布局检查的校验。
    for archetype in slots_by_archetype:
        assert title_of(archetype, long_title)["fontSize"] == "subtitle", archetype

    # 极长的标题退到最小一档后按容量截断，加省略号。
    huge = title_of("curve_annotation", "很长的标题" * 30)
    assert huge["fontSize"] == "body"
    assert huge["text"].endswith("…")
    assert len(huge["text"]) < len("很长的标题" * 30)


def test_mock_scenes_pass_with_long_titles() -> None:
    """Mock 导演给每一镜的场景都要过得了校验，标题长一点也不例外（没有 key 也能走通全流程）。"""
    import asyncio

    from app.services.director import Director
    from app.services.llm.mock import MockLLMClient

    director = Director(MockLLMClient())
    normal = {"palette": "emerald", "fontScale": 1, "motion": "normal"}
    large = {**normal, "fontScale": 1.2}
    long_title = "想象你站在山坡上，蒙着眼（改过标题）"
    for index in range(9):
        for preset in (normal, large):
            result = asyncio.run(
                director.scene(
                    shot_id=f"shot_{index}",
                    shot_title=long_title,
                    narration="一段旁白。",
                    visual="",
                    duration=8,
                    index=index,
                    total=9,
                    topic="梯度下降",
                    style=preset,
                )
            )
            assert result.success, (index, preset, result.issues)

    # 带 Manim 片段的场景（标题是直接写死的元素，不走布局原型）同样按项目的字号缩放适配。
    clip = asyncio.run(
        director.scene(
            shot_id="shot_clip",
            shot_title=long_title,
            narration="一段旁白。",
            visual="",
            duration=8,
            components=["video"],
            index=0,
            total=1,
            topic="梯度下降",
            style=large,
        )
    )
    assert clip.success, clip.issues
    assert clip.scene["elements"][0]["props"]["fontSize"] == "subtitle"


def _line_chart(scene: dict) -> dict:
    return next(element for element in scene["elements"] if element["type"] == "line_chart")


def test_mock_edit_adds_and_removes_a_line_chart() -> None:
    """Mock 导演认得「加一条折线图」，新增的元素要过得了场景校验，且不叠在原有内容上。"""
    # 正文区下方放得下：接在已有内容下面，高 420。
    roomy = validate_scene(
        {
            "scene_id": "shot_1",
            "title": "损失曲线",
            "duration": 8,
            "canvas": {"width": 1080, "height": 1920, "background": "#0E1116"},
            "elements": [
                {
                    "id": "title",
                    "type": "text",
                    "props": {"x": 80, "y": 220, "width": 920, "height": 90, "text": "损失"},
                },
                {
                    "id": "lead",
                    "type": "text",
                    "props": {"x": 80, "y": 400, "width": 920, "height": 80, "text": "随轮次下降"},
                },
            ],
        }
    ).scene
    added = _mock_edit(roomy, "加一条折线图")
    chart = _line_chart(added)
    assert [element["id"] for element in added["elements"]] == ["title", "lead", "line_chart"]
    assert (
        chart["props"]["x"],
        chart["props"]["y"],
        chart["props"]["width"],
        chart["props"]["height"],
    ) == (
        80,
        504,
        920,
        420,
    )
    # 剩余空间不足 420 时压低高度（至少 300）。
    snug = _mock_edit(
        {
            **roomy,
            "elements": [
                roomy["elements"][0],
                {
                    "id": "lead",
                    "type": "text",
                    "props": {"x": 80, "y": 1006, "width": 920, "height": 80, "text": "靠下"},
                },
            ],
        },
        "加一条折线图",
    )
    snug_chart = _line_chart(snug)
    assert (snug_chart["props"]["y"], snug_chart["props"]["height"]) == (1110, 350)
    assert validate_scene(snug).success, validate_scene(snug).issue_lines()

    # 画面已经排满时（迭代流程占满正文区）：折线图成为主画面，只保留标题。
    pipeline = build_mock_scene(
        {"id": "shot_2", "title": "迭代流程", "narration": "每一轮迭代。", "duration": 10}, index=3
    )
    scene = validate_scene(pipeline).scene
    replaced = _mock_edit(scene, "加一条折线图")
    assert [element["id"] for element in replaced["elements"]] == ["title", "line_chart"]
    assert {animation["target"] for animation in replaced["animations"]} == {"title", "line_chart"}
    chart = _line_chart(replaced)
    assert (chart["props"]["y"], chart["props"]["height"]) == (360, 620)
    assert [item["name"] for item in chart["props"]["series"]] == ["训练集", "验证集"]
    assert [a["end"] for a in replaced["animations"] if a["target"] == "line_chart"] == [2.4]
    result = validate_scene(replaced)
    assert result.success, result.issue_lines()

    # 已有折线图时不重复加；「去掉折线图」只删折线图，别的元素不动。
    assert [element["id"] for element in _mock_edit(replaced, "再加一条折线")["elements"]] == [
        "title",
        "line_chart",
    ]
    removed = _mock_edit(added, "去掉折线图")
    assert [element["id"] for element in removed["elements"]] == ["title", "lead"]
    assert "line_chart" not in {animation["target"] for animation in removed["animations"]}
