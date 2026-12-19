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
