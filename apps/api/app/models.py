"""ORM 模型（Project / Shot / Asset / SceneVersion / RenderJob / AiJob）。

分镜（Shot）直接挂在 Project 下并持有当前 Scene DSL；每次 AI 生成或用户修改
都会写入一条 SceneVersion，用于失败回滚与历史追溯（PRD §10）。
素材（Asset）是项目上传的图片 / 视频 / 音频，场景通过 `media://<key>` 引用。
"""

from __future__ import annotations

import math
import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


def _uuid() -> str:
    return str(uuid.uuid4())


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(120))
    topic: Mapped[str] = mapped_column(Text)
    audience: Mapped[str | None] = mapped_column(Text, nullable=True)
    # draft → planned → scripted → storyboarded → exported
    status: Mapped[str] = mapped_column(String(32), default="draft")
    plan: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    llm_provider: Mapped[str] = mapped_column(String(32), default="mock")
    """项目级样式预设：配色 / 字号缩放 / 动效强度。"""
    style_preset: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    """项目描述（可选）。"""
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    """用户最初的输入：类型（主题 / 文字 / Markdown / TXT / 脚本 / 公式 / 代码）与原文。

    策划与脚本生成时把它作为资料。
    """
    source_kind: Mapped[str | None] = mapped_column(String(16), nullable=True)
    source_content: Mapped[str | None] = mapped_column(Text, nullable=True)
    """创作要求（PRD §5.2.1）：主题、受众、时长、内容重点、表达方式、输出比例，以及各字段的来源。"""
    brief: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    subtitle_style: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    """项目级字幕样式（PRD §5.7.2）：位置 / 字体 / 颜色 / 字号 / 描边 / 关键词高亮 / 动画。"""
    music: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    """项目级背景音乐（PRD §5.7.3）：音频素材的对象 key、音量、淡入淡出、裁剪与循环。"""
    template_key: Mapped[str | None] = mapped_column(String(160), nullable=True)
    """建项目时选的内容模板（PRD §6）：内置 key 或自定义模板 "custom:<id>"。"""
    narrative_pattern: Mapped[str | None] = mapped_column(String(64), nullable=True)
    """叙事节拍模板（第三阶段）：谜题型 / 推导型 / 对比型——管「如何揭示」，与内容模板正交。"""
    publish_copy: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    """发布文案（PRD §5.8.5）：title / description / hashtags，AI 生成后可编辑。"""
    """封面图的对象存储 key：导出成功后自动取成片首帧，也可以手动指定。"""
    cover_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    """全部分镜时长之和（秒），分镜变化时由服务层同步；列表与卡片展示用。"""
    duration: Mapped[float] = mapped_column(Float, default=0.0)
    settings: Mapped[dict] = mapped_column(
        JSON, default=lambda: {"width": 1080, "height": 1920, "fps": 30}
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    shots: Mapped[list[Shot]] = relationship(
        back_populates="project", cascade="all, delete-orphan", order_by="Shot.order_index"
    )
    assets: Mapped[list[Asset]] = relationship(
        back_populates="project", cascade="all, delete-orphan", order_by="Asset.created_at"
    )

    @property
    def origins(self) -> dict | None:
        """创作要求各字段的来源（explicit / inferred），与创作要求存在同一个 JSON 里。"""
        stored = self.brief if isinstance(self.brief, dict) else None
        return (
            dict(stored["origins"]) if stored and isinstance(stored.get("origins"), dict) else None
        )

    @property
    def aspect_ratio(self) -> str:
        """画幅比例（如 9:16），由画布尺寸约分得到。"""
        width = int((self.settings or {}).get("width") or 1080)
        height = int((self.settings or {}).get("height") or 1920)
        divisor = math.gcd(width, height) or 1
        return f"{width // divisor}:{height // divisor}"

    @property
    def cover_url(self) -> str | None:
        """封面图的相对地址（相对 API 根）；没有封面时为 None。"""
        return f"/api/media/{self.cover_key}" if self.cover_key else None


class Shot(Base):
    __tablename__ = "shots"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    order_index: Mapped[int] = mapped_column(Integer, default=0)
    title: Mapped[str] = mapped_column(String(120), default="")
    narration: Mapped[str] = mapped_column(Text, default="")
    visual: Mapped[str] = mapped_column(Text, default="")
    """脚本里这个镜头的核心知识点（一句话）：生成场景与 AI 修改时作为依据，工作台可编辑。"""
    key_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    """脚本给这个镜头的入场转场（none / fade / slide / wipe）：生成分镜时写进 scene.transition。"""
    transition: Mapped[str | None] = mapped_column(String(16), nullable=True)
    """LLM 建议使用的元素类型，生成分镜场景时作为提示。"""
    components: Mapped[list | None] = mapped_column(JSON, nullable=True)
    duration: Mapped[float] = mapped_column(Float, default=8.0)
    scene: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    """生成该场景的原始 layout（archetype + slots），供语义化编辑使用。"""
    layout: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    """用户锁定的元素 id；AI 修改不得改动这些元素及其动画。"""
    locked_elements: Mapped[list | None] = mapped_column(JSON, nullable=True)
    scene_version: Mapped[int] = mapped_column(Integer, default=0)
    dsl_status: Mapped[str] = mapped_column(String(16), default="none")  # none | ok | error
    dsl_errors: Mapped[list | None] = mapped_column(JSON, nullable=True)
    audio_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    audio_duration: Mapped[float | None] = mapped_column(Float, nullable=True)
    voice: Mapped[str | None] = mapped_column(String(64), nullable=True)
    """上次配音实际使用的音色（完整 voice id）。"""
    voice_style: Mapped[str | None] = mapped_column(String(32), nullable=True)
    """上次配音的声音风格（VOICE_STYLES 的 key）；没有选风格时为空。"""
    voice_rate: Mapped[str | None] = mapped_column(String(8), nullable=True)
    """上次配音的语速（归一化的百分比偏移，如 "+10%"）。"""
    subtitles: Mapped[list | None] = mapped_column(JSON, nullable=True)
    """edge-tts 的词级时间戳，供字幕与后续动画锚点使用。"""
    narration_cues: Mapped[list | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    project: Mapped[Project] = relationship(back_populates="shots")
    versions: Mapped[list[SceneVersion]] = relationship(
        back_populates="shot", cascade="all, delete-orphan", order_by="SceneVersion.version"
    )

    @property
    def has_audio(self) -> bool:
        return bool(self.audio_key)


class Asset(Base):
    """项目素材（图片 / 视频 / 音频）：对象存储里的原文件，场景通过 `media://<key>` 引用。"""

    __tablename__ = "assets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    # image | video | audio
    kind: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(120))
    """原文件的对象 key。key 不可变：素材不会被覆盖，引用它的场景始终指向同一份内容。"""
    key: Mapped[str] = mapped_column(String(512))
    """缩略图（JPEG）的对象 key；音频与生成失败时为空。"""
    thumb_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    content_type: Mapped[str] = mapped_column(String(128))
    size: Mapped[int] = mapped_column(Integer)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    """时长（秒），仅音视频。"""
    duration: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    project: Mapped[Project] = relationship(back_populates="assets")

    @property
    def src(self) -> str:
        return f"media://{self.key}"

    @property
    def aspect_ratio(self) -> str | None:
        """画幅比例（如 4:3），由素材宽高约分得到；没有尺寸信息时为 None。"""
        if not self.width or not self.height:
            return None
        divisor = math.gcd(self.width, self.height) or 1
        return f"{self.width // divisor}:{self.height // divisor}"

    @property
    def thumb_url(self) -> str | None:
        return f"/api/media/{self.thumb_key}" if self.thumb_key else None


class MetricEvent(Base):
    """质量指标埋点（PRD §12）：关键流程的计数与取值，聚合出创作完成率等指标。"""

    __tablename__ = "metric_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    shot_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    kind: Mapped[str] = mapped_column(String(32), index=True)
    value: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ContentTemplate(Base):
    """用户另存的自定义内容模板（PRD §6）：修改过的项目结构沉淀成可复用资产。"""

    __tablename__ = "content_templates"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(120))
    structure: Mapped[list] = mapped_column(JSON)
    """大纲骨架：段落名列表（2~8 项）。"""
    hook: Mapped[str | None] = mapped_column(Text, nullable=True)
    hint: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SceneVersion(Base):
    __tablename__ = "scene_versions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    shot_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("shots.id", ondelete="CASCADE"), index=True
    )
    version: Mapped[int] = mapped_column(Integer)
    scene: Mapped[dict] = mapped_column(JSON)
    # ai | ai_edit | ai_refine | style | user | media | restore
    source: Mapped[str] = mapped_column(String(32))
    # 目前只有 ai_refine 写入：评审回路轨迹（每轮的评分 / 问题 / 是否应用，末尾一项为最终结果）。
    issues: Mapped[list | None] = mapped_column(JSON, nullable=True)
    """这个版本对应的原始 layout（语义编辑的槽位）；恢复版本时一并还原。"""
    layout: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    """这次修改的说明：AI 修改的指令、视觉自检的评分变化等。"""
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    shot: Mapped[Shot] = relationship(back_populates="versions")


class RenderJob(Base):
    __tablename__ = "render_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[str] = mapped_column(
        String(16), default="pending"
    )  # pending | running | succeeded | failed
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    current_step: Mapped[str | None] = mapped_column(String(255), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    output_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    qc: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    """成片质量检测（PRD 第三阶段）：黑帧 / 静音 / 规格的问题清单与统计。"""
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AiJob(Base):
    """长任务（走查 #3）：storyboard / ai_refine / tts 共用一张表，与 RenderJob 契约同构。

    detail 存进度明细（phase / done / total / shots[] / steps[] 与发起时的请求参数），
    result 存终态结构化结果（storyboard 是 review_blocked 的问题清单）。同一项目同时
    只允许一个进行中的任务，由部分唯一索引 uq_ai_jobs_active 兜底。
    """

    __tablename__ = "ai_jobs"
    __table_args__ = (
        Index(
            "uq_ai_jobs_active",
            "project_id",
            unique=True,
            postgresql_where=text("status IN ('pending', 'running')"),
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    # storyboard | ai_refine | tts
    kind: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(
        String(16), default="pending"
    )  # pending | running | succeeded | failed | cancelled
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    current_step: Mapped[str | None] = mapped_column(String(255), nullable=True)
    detail: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    """进度明细：{ phase, done, total, shots: [...], steps: [...], request }。"""
    target_shot_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    """作用对象是单个镜头（ai_refine）时的分镜 id；storyboard / tts 为空。"""
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    """终态结构化结果，按 kind 不同；review_blocked 的问题清单在这里。"""
    error_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # review_blocked | llm_error | tts_error | interrupted | internal_error | NULL
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    cancel_requested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    """非空即已请求取消；调度循环据此中断剩余镜头。"""
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
