from app.schemas.scene import DSL_VERSION, validate_scene


def _scene(**overrides) -> dict:
    scene = {
        "scene_id": "shot_1",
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
                "id": "curve",
                "type": "function_curve",
                "props": {
                    "x": 120,
                    "y": 400,
                    "width": 840,
                    "height": 800,
                    "xMin": 0,
                    "xMax": 10,
                    "yMin": 0,
                    "yMax": 10,
                    "points": [{"x": 0, "y": 0}, {"x": 10, "y": 10}],
                },
            },
        ],
        "animations": [{"type": "draw", "target": "curve", "start": 0.5, "end": 2}],
    }
    scene.update(overrides)
    return scene


def test_valid_scene_is_normalized_with_defaults() -> None:
    result = validate_scene(_scene())
    assert result.success, result.issue_lines()
    scene = result.scene
    assert scene["dsl_version"] == DSL_VERSION
    # 背景默认跟随设计令牌，而不是写死的色值。
    assert scene["canvas"]["background"] == "background"
    assert scene["animations"][0]["easing"] == "ease_in_out"
    # 默认值被补齐
    assert scene["elements"][1]["props"]["smooth"] is False


def test_color_and_font_size_accept_design_tokens() -> None:
    scene = _scene()
    scene["canvas"]["background"] = "background"
    scene["elements"][0]["props"].update({"color": "accent", "fontSize": "title"})
    scene["elements"][1]["props"].update({"stroke": "warm", "fill": "#34D399"})
    result = validate_scene(scene)
    assert result.success, result.issue_lines()
    # 令牌名原样保留：渲染时才按场景的样式预设解析。
    assert result.scene["elements"][0]["props"] == {
        "x": 80,
        "y": 220,
        "width": 920,
        "height": 90,
        "text": "你好",
        "color": "accent",
        "fontSize": "title",
    }
    assert result.scene["elements"][1]["props"]["stroke"] == "warm"
    assert result.scene["elements"][1]["props"]["fill"] == "#34D399"


def test_unknown_color_token_is_rejected_with_token_list() -> None:
    scene = _scene()
    scene["elements"][0]["props"]["color"] = "red-ish"
    result = validate_scene(scene)
    assert not result.success
    issue = next(i for i in result.issues if i.path == "elements[0].props.color")
    assert "red-ish" in issue.message and "accent" in issue.message and "#RRGGBB" in issue.message

    # CSS 颜色单词与 rgb() 不在契约内：LLM 必须落到令牌或十六进制色值。
    scene["elements"][0]["props"]["color"] = "rgb(255, 0, 0)"
    assert not validate_scene(scene).success


def test_unknown_type_token_is_rejected() -> None:
    scene = _scene()
    scene["elements"][0]["props"]["fontSize"] = "huge"
    result = validate_scene(scene)
    assert not result.success
    issue = next(i for i in result.issues if i.path == "elements[0].props.fontSize")
    assert "huge" in issue.message and "title" in issue.message

    scene["elements"][0]["props"]["fontSize"] = 0
    assert not validate_scene(scene).success


def test_matrix_bracket_color_accepts_tokens_and_keywords() -> None:
    scene = _scene()
    scene["elements"].append(
        {
            "id": "m",
            "type": "matrix",
            "props": {
                "x": 80,
                "y": 400,
                "width": 400,
                "height": 200,
                "values": [[1, 0], [0, 1]],
                "bracketColor": "muted",
                "stroke": "none",
            },
        }
    )
    assert validate_scene(scene).success
    scene["elements"][2]["props"]["bracketColor"] = "not-a-color"
    result = validate_scene(scene)
    assert not result.success
    assert any(i.path == "elements[2].props.bracketColor" for i in result.issues)


def test_unknown_element_type_reports_path() -> None:
    scene = _scene()
    scene["elements"].append({"id": "x", "type": "hologram", "props": {}})
    result = validate_scene(scene)
    assert not result.success
    assert any(i.path == "elements[2].type" and "hologram" in i.message for i in result.issues)


def test_prop_range_violation_reports_nested_path() -> None:
    scene = _scene()
    scene["elements"][0]["props"]["width"] = -1
    result = validate_scene(scene)
    assert not result.success
    assert any(i.path == "elements[0].props.width" for i in result.issues)


def test_text_element_requires_text() -> None:
    scene = _scene()
    scene["elements"][0]["props"]["text"] = ""
    result = validate_scene(scene)
    assert not result.success
    assert any(i.path == "elements[0].props.text" for i in result.issues)


def test_animation_target_must_exist_and_fit_duration() -> None:
    scene = _scene()
    scene["animations"].append({"type": "fade_in", "target": "ghost", "start": 0, "end": 1})
    scene["animations"].append({"type": "fade_in", "target": "title", "start": 4, "end": 9})
    result = validate_scene(scene)
    assert not result.success
    paths = {i.path for i in result.issues}
    assert "animations[1].target" in paths
    assert "animations[2].end" in paths


def test_duplicate_ids_rejected() -> None:
    scene = _scene()
    scene["elements"][1]["id"] = "title"
    result = validate_scene(scene)
    assert not result.success
    assert any(i.path == "elements[1].id" for i in result.issues)


def test_text_change_only_for_text_elements() -> None:
    scene = _scene()
    scene["animations"].append(
        {
            "type": "text_change",
            "target": "curve",
            "start": 0,
            "end": 1,
            "steps": [{"time": 0, "text": "x"}],
        }
    )
    result = validate_scene(scene)
    assert not result.success
    assert any("text_change" in i.message for i in result.issues)


def test_animation_word_anchor_format_is_validated() -> None:
    scene = _scene()
    scene["animations"].append(
        {"type": "fade_in", "target": "title", "start": 1, "end": 2, "at": "word:梯度+0.3"}
    )
    result = validate_scene(scene)
    assert result.success, result.issue_lines()

    scene["animations"][-1]["at"] = "gradient"
    result = validate_scene(scene)
    assert not result.success
    assert any(i.path.endswith(".at") for i in result.issues)


def test_flowchart_edge_must_reference_existing_node() -> None:
    scene = _scene()
    scene["elements"].append(
        {
            "id": "flow",
            "type": "flowchart",
            "props": {
                "x": 80,
                "y": 400,
                "width": 920,
                "height": 600,
                "nodes": [{"id": "a", "label": "A", "x": 0, "y": 0, "width": 200, "height": 100}],
                "edges": [{"from": "a", "to": "zzz"}],
            },
        }
    )
    result = validate_scene(scene)
    assert not result.success
    assert any(i.path == "elements[2].props.edges[0].to" for i in result.issues)


def _line_chart(**overrides) -> dict:
    props = {
        "x": 80,
        "y": 500,
        "width": 920,
        "height": 600,
        "series": [
            {"name": "训练集", "values": [0.9, 0.6, 0.4, 0.3]},
            {"name": "验证集", "values": [1.0, 0.7, 0.5, 0.45]},
        ],
        "labels": ["第 1 轮", "第 2 轮", "第 3 轮", "第 4 轮"],
    }
    props.update(overrides)
    return {"id": "loss", "type": "line_chart", "props": props}


def test_line_chart_fills_defaults_and_reports_cross_check_paths() -> None:
    scene = _scene()
    scene["elements"].append(_line_chart())
    result = validate_scene(scene)
    assert result.success, result.issue_lines()
    props = result.scene["elements"][2]["props"]
    assert props["showPoints"] is True
    assert props["smooth"] is False
    assert "yMin" not in props and "yMax" not in props

    def only_issue(element: dict) -> tuple[str, str]:
        scene["elements"][2] = element
        failed = validate_scene(scene)
        assert not failed.success
        assert len(failed.issues) == 1, failed.issue_lines()
        return (failed.issues[0].path, failed.issues[0].message)

    # 与 TS 侧三条 refine 的路径、文案一致：回传给 LLM 修复时指到具体的字段。
    assert only_issue(
        _line_chart(labels=None, series=[{"values": [1, 2]}, {"values": [1, 2, 3]}])
    ) == (
        "elements[2].props.series",
        "各条 series 的数值个数必须一致",
    )
    assert only_issue(_line_chart(labels=["a", "b"])) == (
        "elements[2].props.labels",
        "labels 的个数必须与每条 series 的数值个数一致",
    )
    assert only_issue(_line_chart(yMin=5, yMax=5)) == (
        "elements[2].props.yMin",
        "yMin 必须小于 yMax",
    )
    # 只给一端范围可以，另一端渲染时按数据取整。
    scene["elements"][2] = _line_chart(yMin=0)
    assert validate_scene(scene).success
    # 结构约束：至少 2 个值、最多 6 条 series、yMax 必须为正。
    for broken, path in (
        (_line_chart(series=[{"values": [1]}]), "elements[2].props.series[0].values"),
        (_line_chart(series=[{"values": [1, 2]}] * 7), "elements[2].props.series"),
        (_line_chart(yMax=0), "elements[2].props.yMax"),
    ):
        scene["elements"][2] = broken
        failed = validate_scene(scene)
        assert any(i.path == path for i in failed.issues), (path, failed.issue_lines())


def test_image_annotations_are_relative_to_the_picture() -> None:
    def image(**overrides) -> dict:
        props = {
            "x": 640,
            "y": 1250,
            "width": 360,
            "height": 220,
            "src": "media://fixtures/figure.png",
            "aspectRatio": 1.5,
            "annotations": [
                {"x": 0.5, "y": 0.5, "text": "关键区域", "at": 1.5},
                {"x": 0.1, "y": 0.2, "width": 0.3, "height": 0.4, "text": "边缘"},
            ],
        }
        props.update(overrides)
        return {"id": "figure", "type": "image", "props": props}

    scene = _scene()
    scene["elements"].append(image())
    result = validate_scene(scene)
    assert result.success, result.issue_lines()
    assert result.scene["elements"][2]["props"]["annotations"] == [
        {"x": 0.5, "y": 0.5, "text": "关键区域", "at": 1.5},
        {"x": 0.1, "y": 0.2, "width": 0.3, "height": 0.4, "text": "边缘"},
    ]
    for broken, path in (
        (
            image(annotations=[{"x": 1.2, "y": 0.5, "text": "出界"}]),
            "elements[2].props.annotations[0].x",
        ),
        (
            image(annotations=[{"x": 0.5, "y": 0.5, "text": ""}]),
            "elements[2].props.annotations[0].text",
        ),
        (
            image(annotations=[{"x": 0.5, "y": 0.5, "text": "点", "at": -1}]),
            "elements[2].props.annotations[0].at",
        ),
        (
            image(annotations=[{"x": 0.5, "y": 0.5, "text": "点"}] * 13),
            "elements[2].props.annotations",
        ),
        (image(aspectRatio=0), "elements[2].props.aspectRatio"),
    ):
        scene["elements"][2] = broken
        failed = validate_scene(scene)
        assert any(i.path == path for i in failed.issues), (path, failed.issue_lines())


def test_tensor_stack_and_shape_without_touching_plain_matrices() -> None:
    def matrix(**overrides) -> dict:
        props = {"x": 600, "y": 1250, "width": 380, "height": 220, "values": [[1, 2], [3, 4]]}
        props.update(overrides)
        return {"id": "tensor", "type": "matrix", "props": props}

    scene = _scene()
    scene["elements"].append(matrix(stack=3, shape=[2, 2, 3]))
    result = validate_scene(scene)
    assert result.success, result.issue_lines()
    assert result.scene["elements"][2]["props"] == {
        "x": 600,
        "y": 1250,
        "width": 380,
        "height": 220,
        "values": [[1, 2], [3, 4]],
        "stack": 3,
        "shape": [2, 2, 3],
    }
    # 普通矩阵不会多出 stack / shape 键：历史场景的规范化输出保持原样。
    scene["elements"][2] = matrix()
    plain = validate_scene(scene)
    assert plain.success, plain.issue_lines()
    assert "stack" not in plain.scene["elements"][2]["props"]
    assert "shape" not in plain.scene["elements"][2]["props"]
    for broken, path in (
        (matrix(stack=0), "elements[2].props.stack"),
        (matrix(stack=7), "elements[2].props.stack"),
        (matrix(shape=[2, 0]), "elements[2].props.shape[1]"),
        (matrix(shape=[2] * 5), "elements[2].props.shape"),
    ):
        scene["elements"][2] = broken
        failed = validate_scene(scene)
        assert any(i.path == path for i in failed.issues), (path, failed.issue_lines())
    # DSL 1.5 及更早的场景解析后归一化为当前版本（回归：1.5 漏在归一化清单外）。
    for historical in ("1.4", "1.5"):
        upgraded = validate_scene(_scene(dsl_version=historical))
        assert upgraded.success, (historical, upgraded.issue_lines())
        assert upgraded.scene["dsl_version"] == DSL_VERSION == "1.6"


# ---------------------------------------------------------------------------
# 运动基元（PRD §5.3.8）：camera / track / morph 的校验与 DSL 1.6
# ---------------------------------------------------------------------------


def test_motion_primitives_validate_and_normalize() -> None:
    scene = _scene()
    scene["elements"].append(
        {
            "id": "dot",
            "type": "shape",
            "props": {
                "x": 200,
                "y": 600,
                "width": 120,
                "height": 120,
                "shape": "circle",
                "fill": "accent",
            },
        }
    )
    scene["animations"] = [
        {
            "type": "camera",
            "target": "camera",
            "start": 0,
            "end": 2,
            "view": {"x": 100, "y": 200, "width": 540, "height": 960},
        },
        {
            "type": "track",
            "target": "title",
            "start": 2,
            "end": 4,
            "from": 0,
            "to": 10,
            "driven": [
                {"element": "title", "prop": "text", "format": "第 {t} 步", "decimals": 0},
                {"element": "dot", "prop": "x", "from": 200, "to": 800},
            ],
        },
        {"type": "morph", "target": "dot", "start": 4, "end": 5, "toElement": "title"},
    ]
    result = validate_scene(scene)
    assert result.success, result.issue_lines()
    assert result.scene["dsl_version"] == DSL_VERSION == "1.6"
    # 归一化补上 easing 缺省。
    assert result.scene["animations"][0]["easing"] == "ease_in_out"


def test_camera_target_must_be_camera_literal() -> None:
    scene = _scene()
    scene["animations"] = [
        {
            "type": "camera",
            "target": "title",
            "start": 0,
            "end": 2,
            "view": {"x": 0, "y": 0, "width": 540, "height": 960},
        },
    ]
    result = validate_scene(scene)
    assert not result.success
    assert any(i.path == "animations[0].camera.target" for i in result.issues)


def test_track_driven_requires_format_or_range_and_known_element() -> None:
    scene = _scene()
    # prop 为 text 却用数值插值：文本会被数字写坏，必须用 format。
    scene["animations"] = [
        {
            "type": "track",
            "target": "title",
            "start": 0,
            "end": 1,
            "from": 0,
            "to": 1,
            "driven": [{"element": "title", "prop": "text", "from": 0, "to": 1}],
        },
    ]
    failed = validate_scene(scene)
    assert not failed.success
    # 缺 from/to 又缺 format、元素不存在。
    scene["animations"] = [
        {
            "type": "track",
            "target": "title",
            "start": 0,
            "end": 1,
            "from": 0,
            "to": 1,
            "driven": [{"element": "ghost", "prop": "x"}, {"element": "title", "prop": "x"}],
        },
    ]
    failed = validate_scene(scene)
    assert not failed.success


def test_morph_rejects_missing_self_or_arrow_targets() -> None:
    scene = _scene()
    scene["elements"].append(
        {
            "id": "arrow",
            "type": "arrow",
            "props": {"x1": 100, "y1": 100, "x2": 400, "y2": 400, "stroke": "accent"},
        }
    )
    scene["animations"] = [
        {"type": "morph", "target": "title", "start": 0, "end": 1, "toElement": "ghost"},
        {"type": "morph", "target": "title", "start": 0, "end": 1, "toElement": "title"},
        {"type": "morph", "target": "title", "start": 0, "end": 1, "toElement": "arrow"},
    ]
    result = validate_scene(scene)
    assert not result.success
    paths = [i.path for i in result.issues]
    assert "animations[0].toElement" in paths
    assert "animations[1].toElement" in paths
    assert "animations[2].toElement" in paths


def test_code_component_validates_line_range() -> None:
    scene = _scene()
    scene["elements"].append(
        {
            "id": "snippet",
            "type": "code",
            "props": {
                "x": 100,
                "y": 300,
                "width": 600,
                "height": 400,
                "code": "a = 1\nb = a + 1",
                "line": 2,
            },
        }
    )
    scene["animations"] = [
        {
            "type": "track",
            "target": "snippet",
            "start": 0,
            "end": 2,
            "from": 1,
            "to": 2,
            "easing": "linear",
            "driven": [{"element": "snippet", "prop": "line", "from": 1, "to": 2, "decimals": 0}],
        },
    ]
    result = validate_scene(scene)
    assert result.success, result.issue_lines()

    scene["elements"][-1]["props"]["line"] = 5
    failed = validate_scene(scene)
    assert not failed.success
    assert any(i.path == "elements[2].props.line" for i in failed.issues)
    # line 缺省为 0（无高亮）也合法。
    scene["elements"][-1]["props"].pop("line")
    assert validate_scene(scene).success
