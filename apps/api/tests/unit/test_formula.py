"""公式排版（KaTeX / LaTeX）：格式识别、语法检查，以及 Scene 校验对 LaTeX 公式的处理。

格式识别规则与 packages/animation/src/formula.ts 等价，这里的用例与 TS 侧 formula.test.ts
使用相同的输入与期望，保证 LLM 输出在两侧得到一致的解释。
"""

from app.core.formula import (
    detect_formula_format,
    latex_plain_text,
    latex_syntax_error,
    resolve_formula_format,
)
from app.schemas.scene import ELEMENT_PROP_MODELS, validate_scene


def _scene(formula_props: dict) -> dict:
    return {
        "scene_id": "shot_1",
        "title": "示例",
        "duration": 5,
        "canvas": {"width": 1080, "height": 1920},
        "elements": [
            {
                "id": "f",
                "type": "formula",
                "props": {"x": 80, "y": 400, "width": 920, "height": 120, **formula_props},
            }
        ],
        "animations": [],
    }


def test_format_is_detected_from_content() -> None:
    assert detect_formula_format(r"\theta \leftarrow \theta - \eta \nabla J(\theta)") == "latex"
    assert detect_formula_format(r"\frac{a}{b}") == "latex"
    assert detect_formula_format("x^{2} + y_{1}") == "latex"
    assert detect_formula_format("a & b") == "latex"
    assert detect_formula_format("θ ← θ − η · ∇J(θ)") == "unicode"
    assert detect_formula_format("IoU = 交集面积 / 并集面积") == "unicode"
    assert detect_formula_format("") == "unicode"


def test_explicit_format_overrides_detection() -> None:
    assert resolve_formula_format({"text": "θ ← θ", "format": "unicode"}) == "unicode"
    assert resolve_formula_format({"text": "θ ← θ", "format": "latex"}) == "latex"
    assert resolve_formula_format({"text": "θ ← θ"}) == "unicode"
    assert resolve_formula_format({"text": r"\alpha", "format": None}) == "latex"


def test_latex_plain_text_matches_ts_side() -> None:
    assert latex_plain_text(r"\frac{a}{b} + x^{2}") == "ab + x2"
    assert latex_plain_text(r"\theta\,\nabla_{\theta} J") == "_ J"
    assert latex_plain_text(r"\begin{bmatrix} a & b \\ c & d \end{bmatrix}") == " a  b \\c  d "
    assert latex_plain_text(r"\sum_{i=1}^{N} \left( x_i \right)") == "_i=1N ( x_i )"
    assert latex_plain_text("θ ← θ − η") == "θ ← θ − η"


def test_latex_syntax_error_reports_structural_problems() -> None:
    assert (
        latex_syntax_error(r"\theta_{t+1} = \theta_t - \eta\,\nabla_{\theta} J(\theta_t)") is None
    )
    assert latex_syntax_error(r"\left( \frac{a}{b} \right)^{2}") is None
    assert latex_syntax_error(r"\{x : x > 0\}") is None
    assert (
        latex_syntax_error(r"\begin{aligned} a &= b \\ \begin{cases} c \end{cases} \end{aligned}")
        is None
    )

    assert '多余的 "}"' in (latex_syntax_error(r"\frac{a}}") or "")
    assert '1 个 "{" 没有闭合' in (latex_syntax_error(r"\frac{a") or "")
    error = latex_syntax_error(r"\left( a + b")
    assert error is not None and "\\left 1 个" in error and "\\right 0 个" in error
    assert "\\end{bmatrix}" in (latex_syntax_error(r"\begin{aligned} a &= b \end{bmatrix}") or "")
    assert "没有闭合" in (latex_syntax_error(r"\begin{bmatrix} a & b") or "")


def test_scene_accepts_latex_formula_and_keeps_explicit_format() -> None:
    result = validate_scene(
        _scene(
            {"text": r"J(\theta)=\frac{1}{2N}\sum_{i=1}^{N}\left(x_i\right)^2", "format": "latex"}
        )
    )
    assert result.success, result.issue_lines()
    assert result.scene is not None
    assert result.scene["elements"][0]["props"]["format"] == "latex"
    # 历史场景的 Unicode 公式没有 format 字段：保持原样，不因升级而被改写。
    legacy = validate_scene(_scene({"text": "θ ← θ − η · ∇J(θ)"}))
    assert legacy.success, legacy.issue_lines()
    assert "format" not in legacy.scene["elements"][0]["props"]
    # 显式 unicode 可以让带 LaTeX 特征的文本按纯文本显示。
    forced = validate_scene(_scene({"text": "a_1^2", "format": "unicode"}))
    assert forced.success, forced.issue_lines()
    assert forced.scene["elements"][0]["props"]["format"] == "unicode"


def test_scene_rejects_broken_latex_with_field_path() -> None:
    result = validate_scene(
        _scene({"text": r"\nabla_{\theta} J(\theta) = \frac{1}{N}\sum_{i=1}^{N"})
    )
    assert not result.success
    # 错误定位到具体元素，信息可直接回传给 LLM 修复。
    assert result.issues[0].path == "elements[0].props"
    assert 'LaTeX 公式的花括号不配对：有 1 个 "{" 没有闭合' in result.issues[0].message


def test_formula_model_is_distinct_from_text() -> None:
    """formula 比 text 多出 format 字段；text 不接受 format 之外的含义但允许扩展字段。"""
    props = ELEMENT_PROP_MODELS["formula"].model_validate(
        {"x": 0, "y": 0, "width": 10, "height": 10, "text": "a", "format": "unicode"}
    )
    assert props.format == "unicode"
