"""导出前检查（PRD §5.8.4）的纯逻辑：空白场景、越界、溢出、公式、音频、字幕与时长。"""

from app.core.export_checks import ShotSnapshot, latex_issues, run_export_checks


def shot(**overrides) -> ShotSnapshot:
    scene = {
        "canvas": {"width": 1080, "height": 1920},
        "elements": [
            {
                "id": "title",
                "type": "text",
                "props": {
                    "x": 80,
                    "y": 220,
                    "width": 920,
                    "height": 90,
                    "text": "你好",
                    "fontSize": 32,
                },
            }
        ],
    }
    base = dict(
        id="s1",
        title="第一镜",
        duration=8.0,
        narration="旁白",
        has_audio=True,
        scene=scene,
        subtitles=[{"start": 0.2, "end": 1.0, "text": "你好"}],
    )
    base.update(overrides)
    return ShotSnapshot(**base)


def codes(shots: list[ShotSnapshot]) -> list[str]:
    return [issue.code for issue in run_export_checks(shots)]


def test_empty_scene_is_an_error() -> None:
    assert codes([shot(scene=None)]) == ["empty_scene"]
    assert codes([shot(scene={"canvas": {}, "elements": []})]) == ["empty_scene"]


def test_element_out_of_canvas_is_a_warning() -> None:
    scene = {
        "canvas": {"width": 1080, "height": 1920},
        "elements": [
            {
                "id": "title",
                "type": "text",
                "props": {
                    "x": 80,
                    "y": 220,
                    "width": 920,
                    "height": 90,
                    "text": "你好",
                    "fontSize": 32,
                },
            },
            {
                "id": "out",
                "type": "shape",
                "props": {"x": 1000, "y": 1800, "width": 400, "height": 300},
            },
        ],
    }
    assert codes([shot(scene=scene)]) == ["element_out_of_canvas"]
    # 箭头取两端点。
    arrows = {
        "canvas": {"width": 1080, "height": 1920},
        "elements": [
            {
                "id": "arrow",
                "type": "arrow",
                "props": {"x": 0, "y": 0, "x1": 100, "y1": 100, "x2": 1200, "y2": 200},
            },
        ],
    }
    assert codes([shot(scene=arrows)]) == ["element_out_of_canvas"]


def test_text_overflow_is_a_warning() -> None:
    scene = {
        "canvas": {"width": 1080, "height": 1920},
        "elements": [
            {
                "id": "long",
                "type": "text",
                "props": {
                    "x": 80,
                    "y": 220,
                    "width": 200,
                    "height": 60,
                    "text": "这一段文字非常长" * 6,
                    "fontSize": 32,
                },
            }
        ],
    }
    assert codes([shot(scene=scene)]) == ["text_overflow"]


def test_formula_parenthesis_problems_are_warnings() -> None:
    assert latex_issues(r"\begin{bmatrix} 1 \end{bmatrix}") == []
    problems = latex_issues(r"\begin{bmatrix} 1")
    assert problems == [r"LaTeX 环境的 \begin 与 \end 不配对"]
    assert latex_issues(r"\left( x") == [r"LaTeX 的 \left 与 \right 不配对"]
    # LaTeX 格式才查：Unicode 公式不做配对检查。
    scene = {
        "canvas": {"width": 1080, "height": 1920},
        "elements": [
            {
                "id": "f",
                "type": "formula",
                "props": {
                    "x": 80,
                    "y": 400,
                    "width": 920,
                    "height": 110,
                    "text": r"\left( x",
                    "fontSize": 52,
                },
            },
        ],
    }
    assert codes([shot(scene=scene)]) == ["formula_error"]


def test_missing_audio_and_bad_subtitles_are_warnings() -> None:
    run_export_checks(
        [
            shot(
                has_audio=False,
                narration="有旁白",
                subtitles=[
                    {"start": 5, "end": 4, "text": "倒挂"},
                    {"start": 0, "end": 9.5, "text": "越界"},
                ],
            )
        ]
    )
    assert codes([shot(has_audio=False, narration="有旁白")]) == ["narration_without_audio"]
    assert "subtitle_invalid" in codes([shot(subtitles=[{"start": 5, "end": 4, "text": "倒挂"}])])
    assert "subtitle_out_of_range" in codes(
        [shot(subtitles=[{"start": 0, "end": 9.5, "text": "越界"}])]
    )


def test_duration_limits() -> None:
    assert codes([shot(duration=0)]) == ["invalid_duration"]
    assert "long_duration" in codes([shot(duration=130)])
    assert codes([shot(duration=8)]) == []
