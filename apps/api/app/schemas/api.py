"""HTTP API 的请求/响应模型。字段使用 snake_case，与前端 src/lib/types.ts 保持一致。"""

from __future__ import annotations

import enum
from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationInfo,
    field_validator,
    model_validator,
)

from app.core.brief import (
    ASPECT_SIZES,
    MAX_FOCUS_POINTS,
    TONES,
    normalize_brief,
)
from app.core.plan import (
    MAX_LIST_ITEMS,
    MAX_OUTLINE_ITEMS,
    MAX_TARGET_DURATION,
    MIN_TARGET_DURATION,
    PlanSection,
    normalize_plan,
)
from app.core.tokens import is_color_value
from app.schemas.scene import ANIMATION_TYPES, ELEMENT_TYPES, TransitionType


class _ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# Project
# ---------------------------------------------------------------------------


class BriefIn(BaseModel):
    """创作要求（PRD §5.2.1）。

    主题与受众同时写在项目的 topic / audience 列上，这里保留是为了整体读写。
    """

    topic: str = Field(default="", max_length=200)
    audience: str = Field(default="", max_length=200)
    target_duration: int = Field(default=60, ge=MIN_TARGET_DURATION, le=MAX_TARGET_DURATION)
    focus_points: list[Annotated[str, Field(max_length=120)]] = Field(
        default_factory=list, max_length=MAX_FOCUS_POINTS
    )
    tone: str = Field(default=TONES[0], max_length=20)
    aspect_ratio: str = Field(default="9:16", max_length=8)

    @field_validator("tone")
    @classmethod
    def _known_tone(cls, value: str) -> str:
        if value not in TONES:
            raise ValueError(f"表达方式必须是：{' / '.join(TONES)}")
        return value

    @field_validator("aspect_ratio")
    @classmethod
    def _known_ratio(cls, value: str) -> str:
        if value not in ASPECT_SIZES:
            raise ValueError(f"输出比例必须是：{' / '.join(ASPECT_SIZES)}")
        return value


class BriefOrigins(BaseModel):
    """各字段的来源：explicit 是用户给出或改过的，inferred 是 AI 推断或系统缺省的。"""

    topic: Literal["explicit", "inferred"] = "inferred"
    audience: Literal["explicit", "inferred"] = "inferred"
    target_duration: Literal["explicit", "inferred"] = "inferred"
    focus_points: Literal["explicit", "inferred"] = "inferred"
    tone: Literal["explicit", "inferred"] = "inferred"
    aspect_ratio: Literal["explicit", "inferred"] = "inferred"


class BriefExtractRequest(BaseModel):
    """从用户输入里提取创作要求。explicit 是用户已经填好的字段：以用户为准，不让 AI 覆盖。"""

    kind: Literal["topic", "text", "markdown", "txt", "script", "formula", "code", "paper"]
    content: str = Field(max_length=200000)
    explicit: BriefIn | None = None

    @field_validator("content")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("请输入内容：主题、一段文字、文档、脚本、公式或代码")
        return stripped


class BriefOut(BaseModel):
    brief: BriefIn
    origins: BriefOrigins
    name: str


class ProjectCreate(BaseModel):
    # 项目名留空用主题；主题可以直接写，也可以只写在创作要求里。两者都没有才报错。
    name: str = Field(default="", max_length=120)
    topic: str = Field(default="", max_length=500)
    audience: str | None = Field(default=None, max_length=500)
    description: str | None = Field(default=None, max_length=2000)
    # 用户最初的输入与创作要求；brief 里的主题 / 受众与 topic / audience 一致（以 brief 为准同步）。
    source_kind: (
        Literal["topic", "text", "markdown", "txt", "script", "formula", "code", "paper"] | None
    ) = None
    source_content: str | None = Field(default=None, max_length=200000)
    brief: BriefIn | None = None
    origins: BriefOrigins | None = None
    # 建项目时选的内容模板（PRD §6）：内置 key 或 "custom:<id>"。
    template_key: str | None = Field(default=None, max_length=160)
    narrative_pattern: str | None = Field(default=None, max_length=64)

    @model_validator(mode="after")
    def _fill_topic_and_name(self) -> ProjectCreate:
        brief_topic = self.brief.topic.strip() if self.brief else ""
        self.topic = self.topic.strip() or brief_topic
        if not self.topic:
            raise ValueError("请给出技术主题：直接填写，或写在创作要求里")
        self.name = self.name.strip() or self.topic[:120]
        return self


class PlanOutlineItem(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    goal: str = Field(default="", max_length=400)


class PlanIn(BaseModel):
    """视频策划（PRD §5.2.2）。八项里的「目标受众」是项目字段（audience），其余七项在这里。"""

    title: str = Field(default="", max_length=120)
    core_points: list[Annotated[str, Field(max_length=200)]] = Field(
        default_factory=list, max_length=MAX_LIST_ITEMS
    )
    narrative_logic: str = Field(default="", max_length=2000)
    outline: list[PlanOutlineItem] = Field(default_factory=list, max_length=MAX_OUTLINE_ITEMS)
    target_duration: int = Field(default=60, ge=MIN_TARGET_DURATION, le=MAX_TARGET_DURATION)
    visual_suggestions: list[Annotated[str, Field(max_length=200)]] = Field(
        default_factory=list, max_length=MAX_LIST_ITEMS
    )
    hook: str = Field(default="", max_length=500)


class PlanRequest(BaseModel):
    """生成策划的请求：不带 section 时生成完整策划，带 section 时只重新生成这一部分。"""

    section: PlanSection | None = None
    target_duration: int | None = Field(
        default=None, ge=MIN_TARGET_DURATION, le=MAX_TARGET_DURATION
    )


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    topic: str | None = Field(default=None, min_length=1, max_length=500)
    audience: str | None = Field(default=None, max_length=500)
    description: str | None = Field(default=None, max_length=2000)
    style_preset: dict | None = None
    subtitle_style: SubtitleStyleIn | None = None
    music: MusicIn | None = None
    template_key: str | None = Field(default=None, max_length=160)
    narrative_pattern: str | None = Field(default=None, max_length=64)
    publish_copy: PublishCopyIn | None = None
    plan: PlanIn | None = None
    brief: BriefIn | None = None
    origins: BriefOrigins | None = None


class ShotOut(_ORM):
    id: str
    project_id: str
    order_index: int
    title: str
    narration: str
    visual: str
    key_message: str | None
    transition: str | None
    components: list | None
    duration: float
    scene: dict | None
    layout: dict | None
    locked_elements: list | None
    scene_version: int
    dsl_status: str
    dsl_errors: list | None
    has_audio: bool
    audio_duration: float | None
    voice: str | None
    voice_style: str | None
    voice_rate: str | None
    subtitles: list | None
    narration_cues: list | None
    updated_at: datetime


class SceneVersionOut(BaseModel):
    """版本快照：列表接口不带 scene，单个版本接口带完整场景。"""

    version: int
    source: str
    source_label: str
    note: str | None
    created_at: datetime
    element_count: int
    layout: dict | None
    scene: dict | None


class AssetOut(_ORM):
    """项目素材：src 是写进场景 `image` / `video` 元素的媒体引用。"""

    id: str
    project_id: str
    # image | video | audio
    kind: str
    name: str
    src: str
    thumb_url: str | None
    content_type: str
    size: int
    width: int | None
    height: int | None
    duration: float | None
    created_at: datetime


class ProjectOut(_ORM):
    id: str
    name: str
    topic: str
    audience: str | None
    status: str
    plan: dict | None
    llm_provider: str
    style_preset: dict | None
    description: str | None
    source_kind: str | None
    """创作要求：主题、受众、时长、内容重点、表达方式、输出比例。

    主题与受众与 topic / audience 列一致。
    """
    brief: dict | None
    """创作要求各字段的来源：explicit（用户给出或改过）/ inferred（AI 推断或系统缺省）。"""
    origins: dict | None
    subtitle_style: dict | None
    music: dict | None
    template_key: str | None
    narrative_pattern: str | None
    publish_copy: dict | None
    duration: float
    aspect_ratio: str
    cover_url: str | None
    created_at: datetime
    updated_at: datetime

    @field_validator("brief")
    @classmethod
    def _present_brief(cls, value: dict | None, info: ValidationInfo) -> dict | None:
        # 存储形态把各字段来源放在 origins 里；输出时分开给，并补上主题与受众（它们各自有列）。
        if value is None:
            return None
        normalized, _ = normalize_brief(
            {**value, "topic": info.data.get("topic"), "audience": info.data.get("audience")}
        )
        return normalized

    @field_validator("plan")
    @classmethod
    def _fill_plan_fields(cls, value: dict | None) -> dict | None:
        # 字段补全之前生成的策划只有旧字段：读到时补齐，前端与脚本生成不必再对缺字段做防御。
        return normalize_plan(value) if value is not None else None


class ProjectDetail(ProjectOut):
    shots: list[ShotOut]


# ---------------------------------------------------------------------------
# Shot
# ---------------------------------------------------------------------------


class HistoryAction(enum.StrEnum):
    """工作台撤销 / 重做 / 跳转操作历史后触发的保存。"""

    UNDO = "undo"
    REDO = "redo"
    JUMP = "jump"


class ShotUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    narration: str | None = Field(default=None, max_length=2000)
    visual: str | None = Field(default=None, max_length=2000)
    key_message: str | None = Field(default=None, max_length=300)
    transition: TransitionType | None = None
    components: list[Annotated[str, Field(min_length=1, max_length=40)]] | None = Field(
        default=None, max_length=12
    )
    duration: float | None = Field(default=None, gt=0, le=120)
    scene: dict | None = None
    layout: dict | None = None
    locked_elements: list[str] | None = None
    subtitles: list[dict] | None = None
    # 这次保存来自撤销 / 重做 / 跳转历史时带上：场景版本的来源与说明据此标注，
    # 而不是笼统的「手动编辑」。
    history_action: HistoryAction | None = None
    history_label: str | None = Field(default=None, max_length=200)


class ShotCreate(BaseModel):
    title: str = Field(default="新分镜", min_length=1, max_length=120)
    narration: str = Field(default="", max_length=2000)
    visual: str = Field(default="", max_length=2000)
    duration: float = Field(default=8, gt=0, le=120)
    after_shot_id: str | None = None


class ReorderRequest(BaseModel):
    order: list[str] = Field(min_length=1)


class ShotSplitRequest(BaseModel):
    """把一个镜头按旁白拆成几个：parts 是拆开后的各段旁白，拼起来必须与原旁白一致。"""

    parts: list[Annotated[str, Field(min_length=1, max_length=2000)]] = Field(min_length=2)


class ShotsMergeRequest(BaseModel):
    """合并镜头：按给出的顺序，必须是项目里相邻的几个镜头。"""

    shot_ids: list[str] = Field(min_length=2)


class AIEditRequest(BaseModel):
    instruction: str = Field(min_length=1, max_length=2000)


class SubtitleStyleIn(BaseModel):
    """项目级字幕样式（PRD §5.7.2）。全部可选：缺省值与没有样式时的渲染完全一致。

    颜色写设计令牌名或 #RRGGBB；存储形态用 camelCase，渲染端（packages/animation）直接消费。
    """

    model_config = ConfigDict(populate_by_name=True)

    position: Literal["bottom", "top"] | None = None
    font: Literal["sans", "serif"] | None = None
    color: str | None = Field(default=None, max_length=64)
    size: int | None = Field(default=None, ge=16, le=96)
    strokeColor: str | None = Field(default=None, max_length=64)
    strokeWidth: float | None = Field(default=None, ge=0, le=8)
    highlightColor: str | None = Field(default=None, max_length=64)
    highlightWords: list[str] | None = None
    animation: Literal["none", "fade", "rise"] | None = None

    @field_validator("color", "strokeColor", "highlightColor")
    @classmethod
    def _check_color(cls, value: str | None) -> str | None:
        if value is not None and not is_color_value(value):
            raise ValueError(f"颜色要写设计令牌名或 #RRGGBB，不认识：{value}")
        return value

    @field_validator("highlightWords")
    @classmethod
    def _check_words(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        words: list[str] = []
        for raw in value:
            word = str(raw).strip()[:20]
            if word and word not in words:
                words.append(word)
        return words[:12]

    def to_storage(self) -> dict:
        """存储形态：丢掉未设的字段，历史数据不会多出键。"""
        return self.model_dump(exclude_none=True)


class MusicIn(BaseModel):
    """项目级背景音乐（PRD §5.7.3）：音频素材的对象 key + 音量 / 淡入淡出 / 裁剪 / 循环。

    key 必须是该项目已上传的音频素材（服务层校验）；其余字段可选，规范化见 core.music。
    """

    key: str = Field(min_length=1, max_length=512)
    volume: float | None = Field(default=None, ge=0, le=1)
    fadeIn: float | None = Field(default=None, ge=0, le=10)
    fadeOut: float | None = Field(default=None, ge=0, le=10)
    trimStart: float | None = Field(default=None, ge=0, le=3600)
    trimEnd: float | None = Field(default=None, ge=0, le=3600)
    loop: bool | None = None


class TemplateCreate(BaseModel):
    """另存自定义内容模板（PRD §6）：修改过的项目结构沉淀成可复用资产。"""

    name: str = Field(min_length=1, max_length=60)
    structure: list[str] = Field(min_length=2, max_length=8)
    hook: str | None = Field(default=None, max_length=200)
    hint: str | None = Field(default=None, max_length=400)

    @field_validator("structure")
    @classmethod
    def _check_structure(cls, value: list[str]) -> list[str]:
        steps = [step.strip()[:20] for step in value if step.strip()]
        if len(steps) < 2:
            raise ValueError("模板结构至少要有 2 个段落")
        return steps


class TemplateOut(BaseModel):
    """内置或自定义模板：key 是内置 key 或 "custom:<id>"。"""

    key: str
    label: str
    structure: list[str]
    hook: str | None = None
    hint: str | None = None
    use: str | None = None
    custom: bool = False
    created_at: datetime | None = None


class SaveTemplateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=60)


class CoverRequest(BaseModel):
    """从最后一次成片选帧做封面（PRD §5.8.5）；title 可选，叠加在封面底部。"""

    time: float = Field(ge=0)
    title: str | None = Field(default=None, max_length=40)


class PublishCopyIn(BaseModel):
    """发布文案的编辑保存（PRD §5.8.5）。"""

    title: str = Field(min_length=1, max_length=60)
    description: str = Field(default="", max_length=400)
    hashtags: list[str] = Field(default_factory=list, max_length=6)


class TTSRequest(BaseModel):
    """配音参数：都不传时沿用分镜上次配音的取值（第一次配音用系统缺省）。

    风格（style）提供音色 / 语速 / 音量的一组缺省值；显式的 voice / rate 可以单独覆盖它。
    """

    voice: str | None = Field(default=None, max_length=64)
    style: str | None = Field(default=None, max_length=32)
    rate: int | None = Field(default=None, ge=-50, le=50, description="语速的百分比偏移")


class RefineRequest(BaseModel):
    """不传 max_rounds 时使用 REFINE_MAX_ROUNDS。"""

    max_rounds: int | None = Field(default=None, ge=1, le=4)


class RefineRoundOut(BaseModel):
    index: int
    score_before: int
    issues: list[dict]
    applied: bool
    note: str


class RefineOut(BaseModel):
    shot: ShotOut
    changed: bool
    initial_score: int
    final_score: int
    verdict: str
    rounds: list[RefineRoundOut]
    remaining_issues: list[dict]


class ReviewIssueOut(BaseModel):
    """一条技术内容审核结果（PRD §5.2.5）：error 阻塞生成分镜，warning / suggestion 只提示。

    字段名用 camelCase（与字幕样式等存储/传输形态一致，前端直接消费）。
    """

    level: str
    code: str
    message: str
    shotIndex: int | None = None
    quote: str | None = None
    suggestion: str | None = None


class ReviewResult(BaseModel):
    """技术内容审核结果：问题清单 + 按级计数 + 生成来源。"""

    issues: list[ReviewIssueOut]
    counts: dict[str, int]
    llm_provider: str


class StoryboardRequest(BaseModel):
    regenerate: bool = False
    # 审核发现 error 级问题后，用户确认忽略再生成时置 True（未确认的生成会被服务端阻止）。
    confirmReviewErrors: bool = False


class ManimRenderRequest(BaseModel):
    """按内置模板渲染一段 Manim 片段。参数按模板的参数 Schema 校验。"""

    template: str = Field(min_length=1)
    params: dict = Field(default_factory=dict)
    duration: float | None = Field(default=None, ge=1, le=120)


class ManimClipOut(BaseModel):
    key: str
    src: str
    duration: float
    width: int
    height: int


# ---------------------------------------------------------------------------
# Render job / meta
# ---------------------------------------------------------------------------


class RenderJobOut(_ORM):
    id: str
    project_id: str
    status: str
    progress: float
    current_step: str | None
    error: str | None
    qc: dict | None = None
    created_at: datetime
    finished_at: datetime | None


# ---------------------------------------------------------------------------
# AI job（长任务，走查 #3）：storyboard / ai_refine / tts 共用一套契约
# ---------------------------------------------------------------------------


class AiJobCreate(BaseModel):
    """发起 AI 任务。请求体按 kind 区分（设计文档 Part B §2.3）。

    storyboard 与 tts 的 runner 已接入；ai_refine 在后端二的 PR 接入，提前发起会得到 400。
    """

    kind: Literal["storyboard", "ai_refine", "tts"]
    # storyboard：沿用同步接口的参数语义。
    regenerate: bool = False
    confirm_review_errors: bool = False
    # ai_refine：单镜任务，target_shot_id 记在这里。
    shot_id: str | None = Field(default=None, max_length=36)
    max_rounds: int | None = Field(default=None, ge=1, le=4)
    # tts：默认只配未配音镜头（mode="missing"），all 是整批重配；shot_ids 可选缩小范围。
    mode: Literal["missing", "all"] = "missing"
    shot_ids: list[str] | None = None
    voice: str | None = Field(default=None, max_length=64)
    style: str | None = Field(default=None, max_length=32)
    rate: int | None = Field(default=None, ge=-50, le=50)

    @model_validator(mode="after")
    def _check_kind_fields(self) -> AiJobCreate:
        if self.kind == "ai_refine" and not self.shot_id:
            raise ValueError("发起 AI 优化必须指定 shot_id")
        if self.kind == "tts" and self.shot_ids is not None and not self.shot_ids:
            # 空数组没有意义（多半是调用方的选择逻辑出了 bug）：拒绝而不是当「不收窄」，
            # 避免 bug 静默放大成整批重配。
            raise ValueError("shot_ids 不能是空数组：要配全部镜头请省略该字段")
        return self

    def to_request(self) -> dict:
        """发起参数存进 detail.request，调度循环按 kind 取用；只存显式给出的字段。"""
        return self.model_dump(exclude={"kind"}, exclude_unset=True)


class AiJobShotOut(BaseModel):
    """明细里一个镜头的进度条目（storyboard / tts）。"""

    shot_id: str
    title: str
    status: str  # pending | running | ok | error | skipped | cancelled
    attempts: int = 0
    step: str | None = None
    """配音任务的一镜内部步骤（合成 / 探测 / 补留白 / 上传）；storyboard 恒为空。"""


class AiJobOut(BaseModel):
    """AI 任务的进度契约（与 RenderJobOut 同构）。done / total / phase / shots / steps
    存在 detail JSON 里，出接口时展开；elapsed_seconds 由 started_at 即时计算不落库。"""

    id: str
    project_id: str
    kind: str
    status: str
    progress: float
    done: int
    total: int
    """done/total 是进度单元口径（首次生成含审核的 1 次，total=N+1），进度条用。"""
    shots_ok: int
    """shots[] 中 status=="ok" 的计数：镜头级「已完成 k 镜」，分母是 shots.length
    （不是 total）。进行中是已落库快照的实时值，终态是最终值，review_blocked 时为 0。"""
    phase: str | None
    current_step: str | None
    shots: list[AiJobShotOut]
    steps: list[dict]
    target_shot_id: str | None
    result: dict | None
    cancel_requested: bool
    error_code: str | None
    error: str | None
    elapsed_seconds: float
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class ComponentMeta(BaseModel):
    element_types: list[str] = ELEMENT_TYPES
    animation_types: list[str] = ANIMATION_TYPES
    canvas: dict = {"width": 1080, "height": 1920, "fps": 30}
