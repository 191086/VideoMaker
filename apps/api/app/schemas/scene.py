"""Scene DSL 的 Python 校验模型。

与 packages/scene-dsl/src/schema.ts 保持等价：zod 是前端的单一事实来源，
本模块用于在 LLM 输出进入系统时做同样的结构校验、参数范围检查与交叉校验。
修改任一侧时必须同步另一侧。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

DSL_VERSION = "1.0"
CANVAS_WIDTH = 1080
CANVAS_HEIGHT = 1920

Easing = Literal["linear", "ease_in", "ease_out", "ease_in_out"]
FontWeight = Literal["normal", "medium", "bold"]
Align = Literal["left", "center", "right"]
TransitionType = Literal["none", "fade", "slide", "wipe"]


class _Base(BaseModel):
    # 允许扩展字段；字段同时接受 snake_case 与 camelCase（alias）。
    model_config = ConfigDict(extra="allow", populate_by_name=True)


# ---------------------------------------------------------------------------
# 元素 props
# ---------------------------------------------------------------------------


class Point(_Base):
    x: float
    y: float


class BoxProps(_Base):
    x: float
    y: float
    width: float = Field(gt=0)
    height: float = Field(gt=0)
    stroke: str | None = None
    fill: str | None = None
    stroke_width: float | None = Field(default=None, gt=0, alias="strokeWidth")
    opacity: float | None = Field(default=None, ge=0, le=1)
    label: str | None = None
    text: str | None = None
    font_size: float | None = Field(default=None, gt=0, alias="fontSize")
    font_weight: FontWeight | None = Field(default=None, alias="fontWeight")
    color: str | None = None
    align: Align | None = None
    radius: float | None = None


class TextProps(BoxProps):
    text: str = Field(min_length=1)


class BoundingBoxProps(BoxProps):
    pass


class ShapeProps(BoxProps):
    shape: Literal["rect", "circle", "ellipse"] = "rect"


class ArrowProps(_Base):
    x: float
    y: float
    width: float | None = Field(default=None, gt=0)
    height: float | None = Field(default=None, gt=0)
    x1: float
    y1: float
    x2: float
    y2: float
    stroke: str | None = None
    stroke_width: float | None = Field(default=None, gt=0, alias="strokeWidth")
    opacity: float | None = Field(default=None, ge=0, le=1)
    label: str | None = None
    head: Literal["end", "none", "both"] = "end"


class CoordinateSystemProps(BoxProps):
    x_min: float = Field(alias="xMin")
    x_max: float = Field(alias="xMax")
    y_min: float = Field(alias="yMin")
    y_max: float = Field(alias="yMax")
    x_label: str | None = Field(default=None, alias="xLabel")
    y_label: str | None = Field(default=None, alias="yLabel")
    ticks: int = Field(default=8, ge=0, le=20)


class FunctionCurveProps(BoxProps):
    x_min: float = Field(alias="xMin")
    x_max: float = Field(alias="xMax")
    y_min: float = Field(alias="yMin")
    y_max: float = Field(alias="yMax")
    points: list[Point] = Field(min_length=2)
    smooth: bool = False
    area_fill: bool = Field(default=False, alias="areaFill")


class FlowchartNode(_Base):
    id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    x: float
    y: float
    width: float = Field(gt=0)
    height: float = Field(gt=0)


class FlowchartEdge(_Base):
    from_: str = Field(min_length=1, alias="from")
    to: str = Field(min_length=1)
    label: str | None = None


class FlowchartProps(BoxProps):
    nodes: list[FlowchartNode] = Field(min_length=1)
    edges: list[FlowchartEdge] = Field(default_factory=list)
    direction: Literal["right", "down"] = "right"


class BarChartProps(BoxProps):
    data: list[float] = Field(min_length=1)
    labels: list[str] | None = None
    y_max: float | None = Field(default=None, gt=0, alias="yMax")


class MatrixProps(BoxProps):
    values: list[list[float]] = Field(min_length=1)
    bracket_color: str | None = Field(default=None, alias="bracketColor")


class ImageProps(BoxProps):
    src: str = Field(min_length=1)
    fit: Literal["contain", "cover"] = "contain"


ELEMENT_PROP_MODELS: dict[str, type[BaseModel]] = {
    "text": TextProps,
    "formula": TextProps,
    "bounding_box": BoundingBoxProps,
    "shape": ShapeProps,
    "arrow": ArrowProps,
    "coordinate_system": CoordinateSystemProps,
    "function_curve": FunctionCurveProps,
    "flowchart": FlowchartProps,
    "bar_chart": BarChartProps,
    "matrix": MatrixProps,
    "image": ImageProps,
}
ELEMENT_TYPES = list(ELEMENT_PROP_MODELS)


# ---------------------------------------------------------------------------
# 动画
# ---------------------------------------------------------------------------


class _AnimationBase(_Base):
    target: str = Field(min_length=1)
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    easing: Easing = "ease_in_out"


class MoveAnimation(_AnimationBase):
    type: Literal["move"]
    to: Point


class ScaleTo(_Base):
    scale: float = Field(gt=0)


class ScaleAnimation(_AnimationBase):
    type: Literal["scale"]
    to: ScaleTo


class FadeInAnimation(_AnimationBase):
    type: Literal["fade_in"]


class FadeOutAnimation(_AnimationBase):
    type: Literal["fade_out"]


class HighlightAnimation(_AnimationBase):
    type: Literal["highlight"]


class DrawAnimation(_AnimationBase):
    type: Literal["draw"]


class TextStep(_Base):
    time: float = Field(ge=0)
    text: str


class TextChangeAnimation(_AnimationBase):
    type: Literal["text_change"]
    steps: list[TextStep] = Field(min_length=1)


Animation = Annotated[
    MoveAnimation
    | ScaleAnimation
    | FadeInAnimation
    | FadeOutAnimation
    | HighlightAnimation
    | DrawAnimation
    | TextChangeAnimation,
    Field(discriminator="type"),
]

ANIMATION_TYPES = [
    "move",
    "scale",
    "fade_in",
    "fade_out",
    "highlight",
    "draw",
    "text_change",
]


# ---------------------------------------------------------------------------
# 场景
# ---------------------------------------------------------------------------


class Canvas(_Base):
    width: float = Field(gt=0)
    height: float = Field(gt=0)
    background: str = "#101827"


class Transition(_Base):
    type: TransitionType = "none"
    duration: float = Field(default=0, ge=0)


class Element(_Base):
    id: str = Field(min_length=1)
    type: str = Field(min_length=1)
    props: dict[str, Any] = Field(default_factory=dict)


class SceneModel(_Base):
    dsl_version: Literal["1.0"] = "1.0"
    scene_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    duration: float = Field(gt=0)
    canvas: Canvas
    elements: list[Element] = Field(min_length=1)
    animations: list[Animation] = Field(default_factory=list)
    transition: Transition = Field(default_factory=Transition)
    narration_ref: str | None = None


# ---------------------------------------------------------------------------
# 校验入口
# ---------------------------------------------------------------------------


@dataclass
class SceneIssue:
    """字段路径（例如 elements[0].props.width）与错误信息。"""

    path: str
    message: str

    def as_dict(self) -> dict[str, str]:
        return {"path": self.path, "message": self.message}


@dataclass
class SceneValidation:
    success: bool
    scene: dict[str, Any] | None = None
    issues: list[SceneIssue] = field(default_factory=list)

    def issue_lines(self) -> list[str]:
        return [f"{issue.path}: {issue.message}" for issue in self.issues]


def _format_loc(loc: tuple[Any, ...]) -> str:
    parts: list[str] = []
    for seg in loc:
        if isinstance(seg, int):
            parts[-1] = f"{parts[-1]}[{seg}]" if parts else str(seg)
        else:
            parts.append(str(seg))
    return ".".join(parts) if parts else "(root)"


def _issues_from_error(error: ValidationError, prefix: tuple[Any, ...] = ()) -> list[SceneIssue]:
    issues: list[SceneIssue] = []
    for err in error.errors():
        loc = prefix + tuple(err["loc"])
        issues.append(SceneIssue(path=_format_loc(loc), message=str(err["msg"])))
    return issues


def _validate_cross(scene: SceneModel) -> list[SceneIssue]:
    issues: list[SceneIssue] = []
    ids: set[str] = set()
    for i, el in enumerate(scene.elements):
        if el.id in ids:
            issues.append(SceneIssue(f"elements[{i}].id", f'元素 id 重复："{el.id}"'))
        ids.add(el.id)
        if el.type == "flowchart":
            node_ids = {
                str(node.get("id")) for node in el.props.get("nodes", []) if isinstance(node, dict)
            }
            for j, edge in enumerate(el.props.get("edges", [])):
                if not isinstance(edge, dict):
                    continue
                for end_key in ("from", "to"):
                    if str(edge.get(end_key)) not in node_ids:
                        issues.append(
                            SceneIssue(
                                f"elements[{i}].props.edges[{j}].{end_key}",
                                f'流程图边引用了不存在的节点 "{edge.get(end_key)}"',
                            )
                        )

    for i, anim in enumerate(scene.animations):
        if anim.target not in ids:
            issues.append(SceneIssue(f"animations[{i}].target", f'动画目标 "{anim.target}" 不存在'))
        if anim.end <= anim.start:
            issues.append(SceneIssue(f"animations[{i}].end", "动画 end 必须大于 start"))
        if anim.end > scene.duration:
            issues.append(
                SceneIssue(
                    f"animations[{i}].end",
                    f"动画结束时间 {anim.end}s 超出场景时长 {scene.duration}s",
                )
            )
        if anim.type == "text_change":
            target = next((el for el in scene.elements if el.id == anim.target), None)
            if target is not None and target.type not in ("text", "formula"):
                issues.append(
                    SceneIssue(
                        f"animations[{i}].target", "text_change 只能作用于 text / formula 元素"
                    )
                )
    return issues


def validate_scene(data: Any) -> SceneValidation:
    """校验 Scene DSL，失败时返回可直接反馈给 LLM 修复的具体字段错误。"""
    try:
        scene = SceneModel.model_validate(data)
    except ValidationError as error:
        return SceneValidation(success=False, issues=_issues_from_error(error))

    issues: list[SceneIssue] = []
    for i, el in enumerate(scene.elements):
        model = ELEMENT_PROP_MODELS.get(el.type)
        if model is None:
            issues.append(
                SceneIssue(
                    f"elements[{i}].type",
                    f'未知组件类型 "{el.type}"，可用类型：{", ".join(ELEMENT_TYPES)}',
                )
            )
            continue
        try:
            props = TypeAdapter(model).validate_python(el.props)
        except ValidationError as error:
            issues.extend(_issues_from_error(error, prefix=("elements", i, "props")))
            continue
        # 用规范化（含默认值）的 props 回写，保证存储形态稳定。
        el.props = props.model_dump(by_alias=True, exclude_none=True)

    issues.extend(_validate_cross(scene))
    if issues:
        return SceneValidation(success=False, issues=issues)
    return SceneValidation(success=True, scene=scene.model_dump(by_alias=True, exclude_none=True))
