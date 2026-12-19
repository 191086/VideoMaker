"""ORM 模型（第一阶段：Project / Shot / SceneVersion / RenderJob）。

分镜（Shot）直接挂在 Project 下并持有当前 Scene DSL；每次 AI 生成或用户修改
都会写入一条 SceneVersion，用于失败回滚与历史追溯（PRD §10）。
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text, func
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


class SceneVersion(Base):
    __tablename__ = "scene_versions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    shot_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("shots.id", ondelete="CASCADE"), index=True
    )
    version: Mapped[int] = mapped_column(Integer)
    scene: Mapped[dict] = mapped_column(JSON)
    source: Mapped[str] = mapped_column(String(32))  # ai | ai_edit | ai_refine | style | user
    # 目前只有 ai_refine 写入：评审回路轨迹（每轮的评分 / 问题 / 是否应用，末尾一项为最终结果）。
    issues: Mapped[list | None] = mapped_column(JSON, nullable=True)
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
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
