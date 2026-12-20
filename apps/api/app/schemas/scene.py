"""Scene DSL 的 Python 校验模型。

与 packages/scene-dsl/src/schema.ts 保持等价：zod 是前端的单一事实来源，
本模块用于在 LLM 输出进入系统时做同样的结构校验、参数范围检查与交叉校验。
修改任一侧时必须同步另一侧。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    TypeAdapter,
    ValidationError,
    field_validator,
    model_validator,
)

from app.core.formula import latex_syntax_error, resolve_formula_format
from app.core.tokens import (
    color_token_help,
    is_color_value,
    is_type_token,
    type_token_help,
)
from app.schemas.issues import SceneIssue

DSL_VERSION = "1.6"

Easing = Literal["linear", "ease_in", "ease_out", "ease_in_out"]
FontWeight = Literal["normal", "medium", "bold"]
Align = Literal["left", "center", "right"]
TransitionType = Literal["none", "fade", "slide", "wipe"]
# 可选项必须与 design-tokens.json 的 palettes / motion / density 键一致，
# 由 tests/unit/test_tokens.py 守护。
StylePalette = Literal["emerald", "blue", "violet", "amber", "crimson", "ice", "gold", "mint"]
MotionType = Literal["calm", "normal", "energetic"]
Density = Literal["compact", "normal", "comfortable"]


def _require_color_value(value: str) -> str:
    if not is_color_value(value):
        raise ValueError(
            f'颜色 "{value}" 无效：请使用设计令牌名（{color_token_help()}）或 #RRGGBB 色值'
        )
    return value


def _check_font_size(value: Any) -> Any:
    if isinstance(value, str) and not is_type_token(value):
        raise ValueError(f'字号 "{value}" 无效：请使用字阶令牌（{type_token_help()}）或正数像素值')
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value <= 0:
        raise ValueError(f"字号必须大于 0，收到 {value}")
    return value


# 颜色：设计令牌名（如 "accent"）或十六进制色值；渲染时由 SceneRenderer 解析。
ColorValue = Annotated[str, StringConstraints(min_length=1), AfterValidator(_require_color_value)]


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
    stroke: ColorValue | None = None
    fill: ColorValue | None = None
    stroke_width: float | None = Field(default=None, gt=0, alias="strokeWidth")
    opacity: float | None = Field(default=None, ge=0, le=1)
    label: str | None = None
    text: str | None = None
    # 字号：字阶令牌名（跟随项目字号缩放）或具体像素值。
    font_size: float | str | None = Field(default=None, alias="fontSize")
    font_weight: FontWeight | None = Field(default=None, alias="fontWeight")
    color: ColorValue | None = None
    align: Align | None = None
    valign: Literal["top", "middle", "bottom"] | None = None
    radius: float | None = None

    @field_validator("font_size")
    @classmethod
    def _validate_font_size(cls, value: Any) -> Any:
        return _check_font_size(value)


class TextProps(BoxProps):
    text: str = Field(min_length=1)


class FormulaProps(TextProps):
    """数学公式：LaTeX（KaTeX 排版）或 Unicode 数学符号文本；缺省时按内容自动识别。"""

    format: Literal["latex", "unicode"] | None = None

    @model_validator(mode="after")
    def _check_latex(self) -> FormulaProps:
        if resolve_formula_format({"text": self.text, "format": self.format}) == "latex":
            error = latex_syntax_error(self.text)
            if error:
                raise ValueError(error)
        return self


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
    stroke: ColorValue | None = None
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
    bracket_color: ColorValue | None = Field(default=None, alias="bracketColor")
    # 叠成几层来表现张量的一个维度：缺省 1（平面的矩阵），2~6 时后面的层只画轮廓。
    stack: int | None = Field(default=None, ge=1, le=6)
    # 各维大小的标注（如 [2, 3, 4]）；省略时不显示。
    shape: list[Annotated[int, Field(gt=0)]] | None = Field(
        default=None, min_length=1, max_length=4
    )


class CodeProps(BoxProps):
    """代码执行过程（PRD §5.3.6）：等宽逐行 + 行号；line 是当前执行行（track 驱动 = 逐步执行）。"""

    code: str = Field(min_length=1, max_length=2000)
    line: int | None = Field(default=None, ge=0)
    label: str | None = None


class IouDemoProps(BoxProps):
class IouDemoProps(BoxProps):
    # IoU 交并比演示组件属性，与 TS iouDemoProps 一一对应，全部可选
    pred_x: Optional[float] = Field(default=None, alias='predX', ge=0, le=1)      # 预测框左上角 x（0–1，缺省 0.35）
    pred_y: Optional[float] = Field(default=None, alias='predY', ge=0, le=1)      # 预测框左上角 y（0–1，缺省 0.30）
    pred_w: Optional[float] = Field(default=None, alias='predW', ge=0.05, le=1)   # 预测框宽（0–1，缺省 0.40）
    pred_h: Optional[float] = Field(default=None, alias='predH', ge=0.05, le=1)   # 预测框高（0–1，缺省 0.40）
    gt_x: Optional[float] = Field(default=None, alias='gtX', ge=0, le=1)          # 真实框左上角 x（0–1，缺省 0.20）
    gt_y: Optional[float] = Field(default=None, alias='gtY', ge=0, le=1)          # 真实框左上角 y（0–1，缺省 0.45）
    gt_w: Optional[float] = Field(default=None, alias='gtW', ge=0.05, le=1)       # 真实框宽（0–1，缺省 0.40）
    gt_h: Optional[float] = Field(default=None, alias='gtH', ge=0.05, le=1)       # 真实框高（0–1，缺省 0.40）
    pred_label: Optional[str] = Field(default=None, alias='predLabel')            # 预测框标签（缺省 预测框 Pred）
    gt_label: Optional[str] = Field(default=None, alias='gtLabel')                # 真实框标签（缺省 真实框 GT）
    iou_label: Optional[str] = Field(default=None, alias='iouLabel')              # 数值条标签（缺省 IoU）
    iou_value: Optional[float] = Field(default=None, alias='iouValue', ge=0, le=1) # 覆盖自动计算的 IoU（0–1）
    intersection_opacity: Optional[float] = Field(default=None, alias='intersectionOpacity', ge=0, le=1) # 交集不透明度（缺省 0.35）
    pred_color: Optional[str] = Field(default=None, alias='predColor')            # 预测框颜色：令牌名或 #RRGGBB（缺省 warning）
    gt_color: Optional[str] = Field(default=None, alias='gtColor')                # 真实框颜色：令牌名或 #RRGGBB（缺省 success）
    intersection_color: Optional[str] = Field(default=None, alias='intersectionColor') # 交集颜色：令牌名或 #RRGGBB（缺省 primary）

    label: str | None = None


class FeatureMapFocus(_Base):
    """feature_map 的高亮窗口（卷积核位置）：可被 track 经 focus.row / focus.col 驱动。"""

    row: int = Field(ge=0)
    col: int = Field(ge=0)
    rows: int = Field(ge=1)
    cols: int = Field(ge=1)


class FeatureMapProps(BoxProps):
    """特征图 / 权重矩阵（PRD §5.3.3~5.3.4）：0~1 网格按值深浅着色。"""

    values: list[list[Annotated[float, Field(ge=0, le=1)]]] = Field(min_length=1)
    focus: FeatureMapFocus | None = None
    focus_color: ColorValue | None = Field(default=None, alias="focusColor")
    show_values: bool | None = Field(default=None, alias="showValues")


class ImageAnnotation(_Base):
    """图上的标注：位置与大小都按「图片实际显示的画面」的相对比例（0~1，左上角为原点）。"""

    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    # 标注框的宽高；都省略时只画一个点标记。
    width: float | None = Field(default=None, ge=0, le=1)
    height: float | None = Field(default=None, ge=0, le=1)
    text: str = Field(min_length=1)
    # 场景的第几秒出现（秒）；省略时随图片一起出现。
    at: float | None = Field(default=None, ge=0)


class ImageProps(BoxProps):
    src: str = Field(min_length=1)
    fit: Literal["contain", "cover"] = "contain"
    # 图片的宽高比（宽 / 高）。给出后图上标注按 fit 之后的实际画面定位；省略时当作图片铺满元素盒。
    aspect_ratio: float | None = Field(default=None, gt=0, alias="aspectRatio")
    annotations: list[ImageAnnotation] | None = Field(default=None, max_length=12)


class LineSeries(_Base):
    name: str | None = None
    values: list[float] = Field(min_length=2)


class LineChartProps(BoxProps):
    """折线图：自带坐标轴的数据折线，可画多条 series；x 轴是等距的类目（不是数值坐标）。"""

    series: list[LineSeries] = Field(min_length=1, max_length=6)
    labels: list[str] | None = None
    y_min: float | None = Field(default=None, alias="yMin")
    y_max: float | None = Field(default=None, gt=0, alias="yMax")
    x_label: str | None = Field(default=None, alias="xLabel")
    y_label: str | None = Field(default=None, alias="yLabel")
    show_points: bool = Field(default=True, alias="showPoints")
    smooth: bool = Field(default=False, alias="smooth")


class ManimSpec(_Base):
    """Manim 模板片段：模板名取自内置模板库，参数由模板的参数 Schema 校验（渲染时）。"""

    template: str = Field(min_length=1)
    params: dict[str, Any] = Field(default_factory=dict)


class VideoProps(BoxProps):
    """视频片段：Manim 数学动画，或媒体库 / 远程 URL 的视频。"""

    # 省略时由服务端按 manim 模板渲染后回填；没有 manim 的视频必须自己给出 src。
    src: str | None = Field(default=None, min_length=1)
    fit: Literal["contain", "cover"] = "contain"
    # 场景的 0 秒对应视频的第几秒。
    start_at: float = Field(default=0, ge=0, alias="startAt")
    # 带 manim 时由服务端渲染后回填 src；LLM 不需要自己找视频地址。
    manim: ManimSpec | None = None

    @model_validator(mode="after")
    def _require_source(self) -> VideoProps:
        if not self.src and self.manim is None:
            raise ValueError(
                "video 元素必须有 src（media://key 或绝对 URL），或用 manim 指定要渲染的模板"
            )
        return self


ELEMENT_PROP_MODELS: dict[str, type[BaseModel]] = {
    "text": TextProps,
    "formula": FormulaProps,
    "bounding_box": BoundingBoxProps,
    "shape": ShapeProps,
    "arrow": ArrowProps,
    "coordinate_system": CoordinateSystemProps,
    "function_curve": FunctionCurveProps,
    "flowchart": FlowchartProps,
    "bar_chart": BarChartProps,
    "line_chart": LineChartProps,
    "matrix": MatrixProps,
    "feature_map": FeatureMapProps,
    "iou_demo": IouDemoProps,
    "code": CodeProps,
    "image": ImageProps,
    "video": VideoProps,
}
ELEMENT_TYPES = list(ELEMENT_PROP_MODELS)


# ---------------------------------------------------------------------------
# 动画
# ---------------------------------------------------------------------------


class _AnimationBase(_Base):
    target: str = Field(min_length=1)
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    at: str | None = None
    easing: Easing = "ease_in_out"

    @field_validator("at")
    @classmethod
    def _check_anchor(cls, value: str | None) -> str | None:
        if value is None:
            return value
        if not value.startswith("word:") or len(value.strip()) <= 5:
            raise ValueError('动画锚点 at 必须形如 "word:梯度" 或 "word:梯度+0.3"')
        return value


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


# ---------------------------------------------------------------------------
# 运动基元（PRD §5.3.8）：camera / track / morph，渲染求值在 packages/animation/src/motion.ts
# ---------------------------------------------------------------------------


class CameraView(_Base):
    x: float
    y: float
    width: float = Field(gt=0)
    height: float = Field(gt=0)


class CameraAnimation(_AnimationBase):
    """场景级推拉摇移：target 固定 "camera"（不指向元素），view 是动画结束时的视窗。"""

    type: Literal["camera"]
    target: Literal["camera"] = "camera"
    view: CameraView


class TrackDriven(_Base):
    """track 的一项驱动：数值属性用 from/to 线性插值，文本属性用 format 模板（{t}）。"""

    element: str = Field(min_length=1)
    prop: str = Field(min_length=1)
    from_: float | None = Field(default=None, alias="from")
    to: float | None = None
    format: str | None = None
    decimals: int | None = Field(default=None, ge=0, le=4)

    @model_validator(mode="after")
    def _check_kind(self) -> TrackDriven:
        if self.prop == "text":
            if self.format is None:
                raise ValueError("driven 的 prop 为 text 时必须用 format 模板")
        elif self.format is None and (self.from_ is None or self.to is None):
            raise ValueError("driven 项必须提供 format（文本）或 from 与 to（数值插值）")
        return self


class TrackAnimation(_AnimationBase):
    """连续参数 t（from → to）同时驱动多个元素的属性（迭代步数驱动公式、曲线上的点）。"""

    type: Literal["track"]
    from_: float = Field(alias="from")
    to: float
    driven: list[TrackDriven] = Field(min_length=1)


class MorphAnimation(_AnimationBase):
    """target 元素连续变换成 toElement 的几何与内容；toElement 被 target 替代、不再渲染。"""

    type: Literal["morph"]
    to_element: str = Field(min_length=1, alias="toElement")


Animation = Annotated[
    MoveAnimation
    | ScaleAnimation
    | FadeInAnimation
    | FadeOutAnimation
    | HighlightAnimation
    | DrawAnimation
    | TextChangeAnimation
    | CameraAnimation
    | TrackAnimation
    | MorphAnimation,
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
    "camera",
    "track",
    "morph",
]


# ---------------------------------------------------------------------------
# 布局原型（与 packages/scene-dsl/src/schema.ts 的 layoutSchema 同步）
# ---------------------------------------------------------------------------

LayoutArchetype = Literal[
    "hero_statement", "curve_annotation", "bar_comparison", "pipeline", "token_attention"
]


class HeroStatementSlots(_Base):
    kicker: str | None = None
    headline: str = Field(min_length=1)
    sub: str | None = None


class ChartSlot(_Base):
    points: list[Point] = Field(min_length=2)
    x_min: float = Field(alias="xMin")
    x_max: float = Field(alias="xMax")
    y_min: float = Field(alias="yMin")
    y_max: float = Field(alias="yMax")
    x_label: str | None = Field(default=None, alias="xLabel")
    y_label: str | None = Field(default=None, alias="yLabel")
    smooth: bool = True
    area_fill: bool = Field(default=True, alias="areaFill")


class AnnotationSlot(_Base):
    at: Point
    text: str = Field(min_length=1)


class CurveAnnotationSlots(_Base):
    title: str = Field(min_length=1)
    chart: ChartSlot
    annotation: AnnotationSlot
    formula: str | None = None
    caption: str | None = None


class PipelineStep(_Base):
    label: str = Field(min_length=1)
    detail: str | None = None


class BarChartSlot(_Base):
    data: list[float] = Field(min_length=1)
    labels: list[str] | None = None
    y_label: str | None = Field(default=None, alias="yLabel")


class BarAnnotationSlot(_Base):
    index: int = Field(ge=0)
    text: str = Field(min_length=1)


class BarComparisonSlots(_Base):
    title: str = Field(min_length=1)
    chart: BarChartSlot
    annotation: BarAnnotationSlot
    formula: str | None = None
    caption: str | None = None


class PipelineSlots(_Base):
    title: str = Field(min_length=1)
    steps: list[PipelineStep] = Field(min_length=2, max_length=6)
    note: str | None = None


class TokenSlot(_Base):
    text: str = Field(min_length=1)
    weight: float | None = Field(default=None, ge=0, le=1)


class TokenAttentionSlots(_Base):
    title: str = Field(min_length=1)
    tokens: list[TokenSlot] = Field(min_length=2, max_length=8)
    focus: int | None = Field(default=None, ge=0)
    note: str | None = None

    @model_validator(mode="after")
    def _check_focus(self) -> TokenAttentionSlots:
        if self.focus is not None and self.focus >= len(self.tokens):
            raise ValueError("focus 必须小于 tokens 数量")
        return self


class _LayoutBase(_Base):
    archetype: str
    density: Density = "normal"


class HeroStatementLayout(_LayoutBase):
    archetype: Literal["hero_statement"]
    slots: HeroStatementSlots


class CurveAnnotationLayout(_LayoutBase):
    archetype: Literal["curve_annotation"]
    slots: CurveAnnotationSlots


class BarComparisonLayout(_LayoutBase):
    archetype: Literal["bar_comparison"]
    slots: BarComparisonSlots


class PipelineLayout(_LayoutBase):
    archetype: Literal["pipeline"]
    slots: PipelineSlots


class TokenAttentionLayout(_LayoutBase):
    archetype: Literal["token_attention"]
    slots: TokenAttentionSlots


Layout = Annotated[
    HeroStatementLayout
    | CurveAnnotationLayout
    | BarComparisonLayout
    | PipelineLayout
    | TokenAttentionLayout,
    Field(discriminator="archetype"),
]


# ---------------------------------------------------------------------------
# 场景
# ---------------------------------------------------------------------------


class Canvas(_Base):
    width: float = Field(gt=0)
    height: float = Field(gt=0)
    # 背景色：设计令牌名或色值。默认跟随令牌 background。
    background: ColorValue = "background"


class Transition(_Base):
    type: TransitionType = "none"
    duration: float = Field(default=0, ge=0)


class StylePreset(_Base):
    palette: StylePalette = "emerald"
    font_scale: float = Field(default=1.0, ge=0.8, le=1.2, alias="fontScale")
    motion: MotionType = "normal"


class Element(_Base):
    id: str = Field(min_length=1)
    type: str = Field(min_length=1)
    props: dict[str, Any] = Field(default_factory=dict)


class SceneModel(_Base):
    # 兼容历史场景的 1.0 ~ 1.4；解析后统一归一化为当前版本。
    dsl_version: Literal["1.0", "1.1", "1.2", "1.3", "1.4", "1.5", "1.6"] = "1.6"
    scene_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    duration: float = Field(gt=0)
    canvas: Canvas
    elements: list[Element] = Field(default_factory=list)
    layout: Layout | None = None
    style: StylePreset | None = None
    animations: list[Animation] = Field(default_factory=list)
    transition: Transition = Field(default_factory=Transition)
    narration_ref: str | None = None

    @field_validator("dsl_version", mode="before")
    @classmethod
    def _normalize_version(cls, value: Any) -> Any:
        """历史 1.0 ~ 1.4 场景在解析后统一归一化为当前版本。"""
        return DSL_VERSION if value in (None, "1.0", "1.1", "1.2", "1.3", "1.4") else value


# ---------------------------------------------------------------------------
# 校验入口
# ---------------------------------------------------------------------------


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


def _line_chart_issues(index: int, props: dict[str, Any]) -> list[SceneIssue]:
    """折线图的交叉校验，与 TS 侧的三条 refine 等价（路径也一致）。"""
    base = f"elements[{index}].props"
    series = props.get("series", [])
    count = len(series[0]["values"]) if series else 0
    issues: list[SceneIssue] = []
    if any(len(item["values"]) != count for item in series):
        issues.append(SceneIssue(f"{base}.series", "各条 series 的数值个数必须一致"))
    labels = props.get("labels")
    if labels is not None and len(labels) != count:
        issues.append(SceneIssue(f"{base}.labels", "labels 的个数必须与每条 series 的数值个数一致"))
    y_min, y_max = props.get("yMin"), props.get("yMax")
    if y_min is not None and y_max is not None and y_min >= y_max:
        issues.append(SceneIssue(f"{base}.yMin", "yMin 必须小于 yMax"))
    return issues


def _validate_cross(scene: SceneModel) -> list[SceneIssue]:
    issues: list[SceneIssue] = []
    ids: set[str] = set()
    for i, el in enumerate(scene.elements):
        if el.id in ids:
            issues.append(SceneIssue(f"elements[{i}].id", f'元素 id 重复："{el.id}"'))
        ids.add(el.id)
        if el.type == "line_chart":
            issues.extend(_line_chart_issues(i, el.props))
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
        if el.type == "code":
            code_text = str(el.props.get("code") or "")
            line_count = code_text.count("\n") + 1
            line = el.props.get("line") or 0
            if line > line_count:
                issues.append(
                    SceneIssue(
                        f"elements[{i}].props.line",
                        f"code 的 line（{line}）超出了代码行数（{line_count} 行）",
                    )
                )
        if el.type == "feature_map":
            values = el.props.get("values") or []
            width = len(values[0]) if values else 0
            for r, row in enumerate(values):
                if len(row) != width:
                    issues.append(
                        SceneIssue(
                            f"elements[{i}].props.values[{r}]",
                            "feature_map 每行长度必须一致"
                            f"（第 0 行 {width} 列，第 {r} 行 {len(row)} 列）",
                        )
                    )
            focus = el.props.get("focus")
            if isinstance(focus, dict):
                if (
                    focus.get("row", 0) + focus.get("rows", 1) > len(values)
                    or focus.get("col", 0) + focus.get("cols", 1) > width
                ):
                    issues.append(
                        SceneIssue(
                            f"elements[{i}].props.focus",
                            f"feature_map 的 focus 窗口超出了网格（{len(values)} 行 × {width} 列）",
                        )
                    )

    for i, anim in enumerate(scene.animations):
        # camera 是场景级基元，target 固定 "camera"，不指向元素。
        if anim.type == "camera":
            if anim.target != "camera":
                issues.append(
                    SceneIssue(f"animations[{i}].target", 'camera 动画的 target 必须是 "camera"')
                )
        elif anim.target not in ids:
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
        if anim.type == "track":
            for j, driven in enumerate(anim.driven):
                driven_el = next((el for el in scene.elements if el.id == driven.element), None)
                if driven_el is None:
                    issues.append(
                        SceneIssue(
                            f"animations[{i}].driven[{j}].element",
                            f'track 驱动的元素 "{driven.element}" 不存在',
                        )
                    )
                elif driven.format is not None and driven_el.type not in ("text", "formula"):
                    issues.append(
                        SceneIssue(
                            f"animations[{i}].driven[{j}].format",
                            "track 的 format 文本只能驱动 text / formula 元素",
                        )
                    )
                elif driven_el.type == "arrow" and driven.from_ is not None:
                    issues.append(
                        SceneIssue(
                            f"animations[{i}].driven[{j}].element",
                            "track 不能驱动 arrow（它没有 x / y / width / height 属性）",
                        )
                    )
        if anim.type == "morph":
            from_el = next((el for el in scene.elements if el.id == anim.target), None)
            to_el = next((el for el in scene.elements if el.id == anim.to_element), None)
            if to_el is None:
                issues.append(
                    SceneIssue(
                        f"animations[{i}].toElement",
                        f'morph 的目标元素 "{anim.to_element}" 不存在',
                    )
                )
            if (from_el is not None and from_el.type == "arrow") or (
                to_el is not None and to_el.type == "arrow"
            ):
                issues.append(
                    SceneIssue(
                        f"animations[{i}].toElement",
                        "morph 不能作用于 arrow（它没有包围盒几何）",
                    )
                )
            if anim.to_element == anim.target:
                issues.append(
                    SceneIssue(
                        f"animations[{i}].toElement",
                        "morph 的 toElement 不能与 target 相同",
                    )
                )
    return issues


def validate_scene(data: Any, *, lint: bool = False) -> SceneValidation:
    """校验 Scene DSL，失败时返回可直接反馈给 LLM 修复的具体字段错误。

    ``lint=True`` 时追加布局检查（安全区 / 重叠 / 文本溢出 / 字号 / 对比度），
    供 LLM 修复回路使用；普通用户保存默认只做结构校验，避免轻微重叠阻塞编辑。
    """
    try:
        scene = SceneModel.model_validate(data)
    except ValidationError as error:
        return SceneValidation(success=False, issues=_issues_from_error(error))

    issues: list[SceneIssue] = []

    # layout 是输入侧的便利协议：进入系统时立即物化为确定几何的元素。
    if scene.layout is not None:
        from app.services.layouts import materialize_layout

        layout_dict = scene.layout.model_dump(by_alias=True, exclude_none=True)
        style_dict = (
            scene.style.model_dump(by_alias=True, exclude_none=True) if scene.style else None
        )
        try:
            elements, default_animations = materialize_layout(
                layout_dict,
                scene_title=scene.title,
                style=style_dict,
                # 原型几何随画幅走：按场景自己的画布取分区与安全区。
                canvas=scene.canvas.model_dump(),
            )
        except (KeyError, TypeError, ValueError) as error:
            return SceneValidation(
                success=False,
                issues=[SceneIssue("layout", f"布局原型无法展开：{error}")],
            )
        explicit = list(scene.elements)
        scene.elements = [Element(**element) for element in elements] + explicit
        if not scene.animations and default_animations:
            max_end = max((float(a["end"]) for a in default_animations), default=0)
            if max_end > scene.duration and max_end > 0:
                factor = max(0.2, scene.duration / max_end)
                default_animations = [
                    {
                        **a,
                        "start": round(float(a["start"]) * factor, 2),
                        "end": round(float(a["end"]) * factor, 2),
                    }
                    for a in default_animations
                ]
            scene.animations = TypeAdapter(list[Animation]).validate_python(default_animations)
        scene.layout = None

    if not scene.elements:
        issues.append(SceneIssue("elements", "场景必须至少包含一个元素或一个 layout"))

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

    from app.services.layouts import clamp_to_safe_area, lint_layout

    scene_dict = scene.model_dump(by_alias=True, exclude_none=True)
    if lint:
        issues = lint_layout(scene_dict)
        if issues:
            return SceneValidation(success=False, issues=issues)
    scene_dict = clamp_to_safe_area(scene_dict)
    return SceneValidation(success=True, scene=scene_dict)


def validate_layout(data: Any) -> SceneValidation:
    """单独校验 layout（用于语义化编辑保存原始槽位）。"""
    try:
        layout = TypeAdapter(Layout).validate_python(data)
    except ValidationError as error:
        return SceneValidation(success=False, issues=_issues_from_error(error))
    return SceneValidation(
        success=True,
        scene=layout.model_dump(by_alias=True, exclude_none=True),
    )
