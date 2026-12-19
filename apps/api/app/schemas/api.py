"""HTTP API 的请求/响应模型。字段使用 snake_case，与前端 src/lib/types.ts 保持一致。"""

from __future__ import annotations

import enum
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.plan import (
    MAX_LIST_ITEMS,
    MAX_OUTLINE_ITEMS,
    MAX_TARGET_DURATION,
    MIN_TARGET_DURATION,
    PlanSection,
    normalize_plan,
)
from app.schemas.scene import ANIMATION_TYPES, ELEMENT_TYPES, TransitionType


class _ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# Project
# ---------------------------------------------------------------------------


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    topic: str = Field(min_length=1, max_length=500)
    audience: str | None = Field(default=None, max_length=500)
    description: str | None = Field(default=None, max_length=2000)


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
    plan: PlanIn | None = None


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
    duration: float
    aspect_ratio: str
    cover_url: str | None
    created_at: datetime
    updated_at: datetime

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


class AIEditRequest(BaseModel):
    instruction: str = Field(min_length=1, max_length=2000)


class TTSRequest(BaseModel):
    voice: str | None = Field(default=None, max_length=64)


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


class StoryboardRequest(BaseModel):
    regenerate: bool = False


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
    created_at: datetime
    finished_at: datetime | None


class ComponentMeta(BaseModel):
    element_types: list[str] = ELEMENT_TYPES
    animation_types: list[str] = ANIMATION_TYPES
    canvas: dict = {"width": 1080, "height": 1920, "fps": 30}
