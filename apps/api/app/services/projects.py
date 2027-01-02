"""项目与分镜的业务逻辑（第一阶段垂直切片）。"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import logging
import math
import re
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import func, select, text
from sqlalchemy.orm import selectinload

from app.core.assets import asset_key, thumb_key_for
from app.core.brief import (
    ASPECT_SIZES,
    BRIEF_FIELDS,
    SUPPORTED_RATIOS,
    normalize_brief,
    normalize_source,
)
from app.core.config import get_settings
from app.core.media import MEDIA_SCHEME, is_media_ref, media_key
from app.core.music import normalize_music
from app.core.narrative import NARRATIVE_PATTERNS, resolve_pattern
from app.core.plan import apply_transition, normalize_plan
from app.core.publish import banned_word_hits
from app.core.review import ReviewIssue, has_errors
from app.core.review import counts as review_counts
from app.core.scene_templates import match_template, template_hint_payload
from app.core.templates import silence_for_shot
from app.models import Asset, ContentTemplate, Project, RenderJob, SceneVersion, Shot
from app.schemas.api import (
    BriefExtractRequest,
    HistoryAction,
    ProjectCreate,
    ProjectUpdate,
    SceneVersionOut,
    ShotCreate,
    ShotUpdate,
)
from app.schemas.scene import (
    SceneIssue,
    SceneValidation,
    validate_layout,
    validate_scene,
)
from app.services import manim as manim_service
from app.services import metrics as metrics_service
from app.services import render as render_service
from app.services import tts as tts_service
from app.services.director import (
    CRITIQUE_FRAME_RATIOS,
    CRITIQUE_PAIR_OFFSET,
    Director,
    RefineResult,
    StillFrame,
    scene_canvas,
)
from app.services.layouts import materialize_layout
from app.services.llm import get_llm, resolve_provider_name
from app.services.storage import get_storage

logger = logging.getLogger(__name__)


class NotFoundError(Exception):
    pass


class SceneValidationError(Exception):
    def __init__(self, issues: list[SceneIssue]) -> None:
        super().__init__("Scene DSL 校验失败")
        self.issues = issues


class ReviewBlockedError(Exception):
    """技术内容审核发现 error 级问题且用户未确认忽略（PRD §5.2.5，HTTP 409）。"""

    def __init__(self, issues: list[ReviewIssue]) -> None:
        errors = sum(1 for issue in issues if issue.level == "error")
        super().__init__(f"技术内容审核发现 {errors} 个错误，修复或确认忽略后再生成分镜")
        self.issues = issues


# ---------------------------------------------------------------------------
# 查询
# ---------------------------------------------------------------------------


async def get_project(db, project_id: str, *, with_shots: bool = False) -> Project:
    stmt = select(Project).where(Project.id == project_id)
    if with_shots:
        stmt = stmt.options(selectinload(Project.shots))
    project = (await db.execute(stmt)).scalar_one_or_none()
    if project is None:
        raise NotFoundError("项目不存在")
    return project


async def get_shot(db, shot_id: str) -> Shot:
    shot = (await db.execute(select(Shot).where(Shot.id == shot_id))).scalar_one_or_none()
    if shot is None:
        raise NotFoundError("分镜不存在")
    return shot


async def get_render_job(db, job_id: str) -> RenderJob:
    job = (await db.execute(select(RenderJob).where(RenderJob.id == job_id))).scalar_one_or_none()
    if job is None:
        raise NotFoundError("渲染任务不存在")
    return job


def _sync_scene_duration(shot: Shot) -> None:
    """让 Scene 的 duration 覆盖所有动画且不短于分镜时长。

    SQLAlchemy 的 JSON 列不跟踪原地修改，必须整体重新赋值才能持久化。
    """
    if not shot.scene:
        return
    max_end = max(
        (float(a.get("end", 0)) for a in shot.scene.get("animations", []) if isinstance(a, dict)),
        default=0,
    )
    duration = max(float(shot.duration), math.ceil(max_end * 10) / 10)
    # 同步后分镜时长与场景时长恒相等：导出按场景时长渲染，检查器按分镜时长展示。
    if float(shot.duration) != duration:
        shot.duration = duration
    if shot.scene.get("duration") != duration:
        shot.scene = {**shot.scene, "duration": duration}


# 版本来源的中文名称，与工作台「历史」面板共用。
VERSION_SOURCE_LABELS = {
    "ai": "AI 生成",
    "ai_edit": "AI 修改",
    "ai_refine": "AI 优化",
    "style": "应用样式",
    "user": "手动编辑",
    "media": "渲染片段",
    "restore": "恢复版本",
    "history": "撤销 / 重做",
    "duplicate": "复制镜头",
    "split": "拆分镜头",
    "merge": "合并镜头",
}

_UNSET = object()


def _version_origin(data: ShotUpdate) -> dict:
    """场景版本的来源与说明。工作台撤销 / 重做 / 跳转历史后的自动保存带 history_action，
    版本列表里要能看出这一版是「撤销了什么」，不能混进手动编辑里。
    """
    action = data.history_action
    label = (data.history_label or "").strip() or None
    match action:
        case HistoryAction.UNDO:
            return {"source": "history", "note": f"撤销：{label}" if label else "撤销"}
        case HistoryAction.REDO:
            return {"source": "history", "note": f"重做：{label}" if label else "重做"}
        case HistoryAction.JUMP:
            return {"source": "history", "note": label or "历史回退"}
        case _:
            return {"source": "user"}


def record_scene_version(
    db,
    shot: Shot,
    *,
    source: str,
    issues: list[dict] | None = None,
    note: str | None = None,
    layout: dict | None | object = _UNSET,
) -> None:
    """显式 insert 而不是 shot.versions.append()，避免在 async 会话中触发隐式懒加载。

    layout 缺省取分镜当前的 layout：版本要能完整还原一个分镜，包括语义编辑用的原始槽位。
    """
    shot.scene_version += 1
    source_layout = shot.layout if layout is _UNSET else layout
    db.add(
        SceneVersion(
            shot_id=shot.id,
            version=shot.scene_version,
            scene=shot.scene,
            source=source,
            issues=issues,
            note=note,
            layout=copy.deepcopy(source_layout) if source_layout else None,
        )
    )


def _invalidate_audio(shot: Shot) -> None:
    """旁白变了：旧配音与字幕失效。"""
    shot.audio_key = None
    shot.audio_duration = None
    shot.subtitles = None
    shot.narration_cues = None


def _reindex(project: Project) -> None:
    for index, shot in enumerate(sorted(project.shots, key=lambda s: s.order_index)):
        shot.order_index = index


# ---------------------------------------------------------------------------
# Project
# ---------------------------------------------------------------------------


async def refresh_project_duration(db, project_id: str) -> None:
    """把项目总时长同步为全部分镜时长之和（SQL 聚合，不依赖内存里是否加载了分镜）。

    原生 SQL 的 UPDATE 不会让会话里的 Project 对象失效：同一个请求里之后再读这个对象，
    要显式刷新 duration，否则拿到的是旧值。
    """
    await db.execute(
        text(
            "UPDATE projects SET duration = COALESCE("
            "(SELECT SUM(duration) FROM shots WHERE shots.project_id = projects.id), 0) "
            "WHERE projects.id = :project_id"
        ),
        {"project_id": project_id},
    )
    project = await db.get(Project, project_id)
    if project is not None:
        await db.refresh(project, attribute_names=["duration"])


def _source_of(project: Project) -> tuple[str, str] | None:
    """用户最初的输入（类型 + 原文），作为策划与脚本生成的事实依据。"""
    if project.source_kind and project.source_content:
        return project.source_kind, project.source_content
    return None


def _given_fields(values: dict) -> dict:
    return {key: value for key, value in values.items() if value not in (None, "", [])}


def _ensure_supported_ratio(ratio: str) -> None:
    if ratio not in SUPPORTED_RATIOS:
        supported = "、".join(SUPPORTED_RATIOS)
        raise ValueError(f"目前只支持 {supported} 的输出比例，{ratio} 暂不可用")


def _write_brief(project: Project, brief: dict, origins: dict | None) -> None:
    """把创作要求写到项目上。

    主题与受众同步到各自的列（策划、脚本与场景生成都从列上读），其余字段与各字段的来源
    一起存进 brief。没给来源时：主题与受众是用户建的，记为显式；其余记为推断。
    """
    normalized, _ = normalize_brief(brief)
    # 没给来源时：主题与受众是用户建项目时给的，记为显式；其余是系统缺省的，记为推断。
    fallback = {
        **{field: "inferred" for field in BRIEF_FIELDS},
        "topic": "explicit",
        "audience": "explicit" if normalized["audience"] else "inferred",
    }
    merged = {field: (origins or {}).get(field) or fallback[field] for field in BRIEF_FIELDS}
    _ensure_supported_ratio(normalized["aspect_ratio"])
    project.topic = normalized["topic"] or project.topic
    project.audience = normalized["audience"] or None
    project.brief = {
        **{k: v for k, v in normalized.items() if k not in ("topic", "audience")},
        "origins": merged,
    }
    width, height = ASPECT_SIZES[normalized["aspect_ratio"]]
    project.settings = {**(project.settings or {}), "width": width, "height": height}


async def extract_brief(data: BriefExtractRequest) -> dict:
    """从用户输入里提取创作要求（不落库）：返回要求、各字段来源与建议的项目名。"""
    director = Director(get_llm())
    brief, origins, name = await director.extract_brief(
        kind=data.kind,
        content=data.content,
        # 只算用户真正填了的字段：没填的保留模型的缺省值，不能当成「用户给的」去覆盖推断结果。
        explicit=_given_fields(data.explicit.model_dump(exclude_unset=True))
        if data.explicit
        else None,
    )
    _ensure_supported_ratio(brief["aspect_ratio"])
    return {"brief": brief, "origins": origins, "name": name}


async def import_script(db, project_id: str) -> Project:
    """把用户已有的视频脚本整理成分镜，替换现有分镜（与重新生成脚本同一口径）。"""
    project = await get_project(db, project_id, with_shots=True)
    content = project.source_content if project.source_kind == "script" else None
    if not content:
        raise ValueError("这个项目没有带视频脚本，无法导入")
    director = Director(get_llm())
    target = int((project.brief or {}).get("target_duration") or 60)
    shots = await director.import_script(content, topic=project.topic, target_duration=target)
    for shot in list(project.shots):
        project.shots.remove(shot)
    for index, item in enumerate(shots):
        project.shots.append(
            Shot(
                order_index=index,
                title=item["title"],
                narration=item["narration"],
                visual=item["visual"],
                key_message=item["key_message"],
                transition=item["transition"],
                duration=item["duration"],
                components=item["components"],
                dsl_status="none",
            )
        )
    project.llm_provider = director.provider
    project.status = "scripted"
    await db.flush()
    await refresh_project_duration(db, project.id)
    await db.commit()
    await db.refresh(project)
    return project


async def create_project(db, data: ProjectCreate) -> Project:
    kind, content = normalize_source(data.source_kind, data.source_content)
    project = Project(
        name=data.name,
        topic=data.topic,
        audience=data.audience,
        description=data.description,
        source_kind=kind,
        source_content=content,
        template_key=data.template_key,
        narrative_pattern=data.narrative_pattern,
        # 创建时就写入真实导演来源：前端徽章在首次生成前如实显示（列默认值是 "mock"，
        # 不写的话真实 LLM 环境下的新项目会一直顶着「Mock 导演」直到第一次生成）。
        # 只取名字不构造客户端：get_llm() 会为真实供应商建 httpx.AsyncClient，没人关闭它。
        llm_provider=resolve_provider_name(),
    )
    if data.brief is not None:
        # 创作要求是主题与受众的来源：建项目时单独填的受众并入进去，
        # 别被创作要求里的空值盖掉。
        brief = data.brief.model_dump()
        if not brief["audience"]:
            brief["audience"] = data.audience or ""
        _write_brief(project, brief, data.origins.model_dump() if data.origins else None)
    db.add(project)
    await db.commit()
    await db.refresh(project)
    return project


async def list_projects(db) -> list[Project]:
    return list((await db.execute(select(Project).order_by(Project.updated_at.desc()))).scalars())


async def update_project(db, project_id: str, data: ProjectUpdate) -> Project:
    project = await get_project(db, project_id)
    changes = data.model_dump(exclude_unset=True)
    # 叙事节拍（第三阶段）：白名单校验，未知 key 直接拒绝（防止静默失效）。
    if changes.get("narrative_pattern") is not None:
        pattern = changes["narrative_pattern"]
        if resolve_pattern(pattern) is None:
            known = ", ".join(NARRATIVE_PATTERNS)
            raise ValueError(f"未知的叙事节拍模板：{pattern}，可用：{known}")
    # 用户编辑过的策划与 LLM 生成的走同一个规范化入口：丢掉空项、截断超长内容。
    if changes.get("plan") is not None:
        changes["plan"] = normalize_plan(changes["plan"])
    # 字幕样式：规范化后整体存储（丢掉未设的字段）。model_dump 已把嵌套模型转成 dict，
    # 所以从原始请求对象上取模型；显式传 null 时仍是 None → 整体清空，恢复缺省渲染。
    if data.subtitle_style is not None:
        changes["subtitle_style"] = data.subtitle_style.to_storage()
    # 发布文案（PRD §5.8.5）：AI 生成后用户可编辑；标签去 # 去空去重。
    if data.publish_copy is not None:
        copy_in = data.publish_copy
        tags: list[str] = []
        for tag in copy_in.hashtags:
            cleaned = tag.lstrip("#").strip()[:20]
            if cleaned and cleaned not in tags:
                tags.append(cleaned)
        changes["publish_copy"] = {
            "title": copy_in.title.strip()[:60],
            "description": copy_in.description.strip()[:400],
            "hashtags": tags,
            "warnings": banned_word_hits(" ".join([copy_in.title, copy_in.description])),
        }
    # 背景音乐：规范化（钳制范围、丢掉缺省值），素材必须是这个项目已上传的音频。
    if data.music is not None:
        settings_music = normalize_music(data.music.model_dump())
        # key 接受裸对象 key 或素材接口返回的 media:// 引用（剥掉前缀统一存裸 key）。
        raw_key = settings_music["key"]
        settings_music["key"] = media_key(raw_key) if is_media_ref(raw_key) else raw_key
        audio = await db.scalar(
            select(Asset).where(
                Asset.project_id == project.id,
                Asset.key == settings_music["key"],
                Asset.kind == "audio",
            )
        )
        if audio is None:
            raise ValueError("背景音乐必须是这个项目已上传的音频素材")
        changes["music"] = settings_music
    # 创作要求：主题 / 受众同步到列上，其余与来源一起存进 brief。
    if changes.get("brief") is not None:
        # 输出比例决定全片画布（安全区、分区与布局原型都按画幅排版）：已经有生成好的场景后不能再改，
        # 否则新旧场景的画布对不上、也无法拼成一条视频。
        requested = normalize_brief(changes["brief"])[0]["aspect_ratio"]
        if requested != project.aspect_ratio:
            rendered = await db.scalar(
                select(func.count())
                .select_from(Shot)
                .where(Shot.project_id == project.id, Shot.scene.isnot(None))
            )
            if rendered:
                raise ValueError(
                    f"已有生成好的分镜，输出比例不能改成 {requested}；要换画幅请新建项目"
                )
        _write_brief(project, changes["brief"], changes.get("origins"))
    for key in ("brief", "origins"):
        changes.pop(key, None)
    if "source_kind" in changes or "source_content" in changes:
        kind, content = normalize_source(
            changes.get("source_kind", project.source_kind),
            changes.get("source_content", project.source_content),
        )
        changes["source_kind"], changes["source_content"] = kind, content
    for key, value in changes.items():
        setattr(project, key, value)
    await db.commit()
    await db.refresh(project)
    return project


async def apply_style_preset(db, project_id: str) -> Project:
    """把项目级 style_preset 重新应用到全部分镜。

    - 带原始 layout 的分镜：重新物化，让字号缩放与动效强度烙入的几何与动画时间跟着更新；
     物化输出的颜色与字号是令牌引用，渲染时按新的配色解析。hero_statement 的标题
     取场景标题而不是分镜标题，与生成时的物化保持一致。
    - 没有原始 layout 的场景（绝对坐标 / AI 修改过的）：只更新 style，
      令牌引用的元素与组件的默认颜色会跟随新预设；历史场景里显式写死的色值保持不变。
    用户手动添加的绝对坐标元素与已有动画保留。
    """
    project = await get_project(db, project_id, with_shots=True)
    if not project.style_preset:
        raise ValueError("项目还没有样式预设")
    for shot in project.shots:
        base = dict(shot.scene or {})
        if not shot.layout and base.get("style") == project.style_preset:
            # 没有原始 layout 且预设未变：没有可重新物化的内容，令牌引用早已按该预设解析。
            continue
        base.setdefault("scene_id", shot.id)
        base.setdefault("title", shot.title)
        base.setdefault("duration", shot.duration)
        base.setdefault("canvas", scene_canvas(_project_canvas(project)))
        base["style"] = project.style_preset
        if shot.layout:
            try:
                elements, default_animations = materialize_layout(
                    shot.layout,
                    scene_title=str(base.get("title") or shot.title),
                    style=project.style_preset,
                    # 重新物化沿用场景自己的画布：横屏项目按横屏的几何排。
                    canvas=base.get("canvas") or _project_canvas(project),
                )
            except (KeyError, TypeError, ValueError) as error:
                logger.warning("分镜 %s 应用样式失败：%s", shot.id, error)
                continue
            animations = base.get("animations") or default_animations
            base = {**base, "elements": elements, "animations": animations}
        validation = validate_scene(base)
        if not validation.success:
            logger.warning(
                "分镜 %s 应用样式后校验失败：%s",
                shot.id,
                [issue.message for issue in validation.issues][:3],
            )
            continue
        shot.scene = validation.scene
        shot.dsl_status = "ok"
        shot.dsl_errors = None
        record_scene_version(db, shot, source="style")
    await db.commit()
    await db.refresh(project)
    return project


async def delete_project(db, project_id: str) -> None:
    stmt = select(Project).where(Project.id == project_id).options(selectinload(Project.assets))
    project = (await db.execute(stmt)).scalar_one_or_none()
    if project is None:
        raise NotFoundError("项目不存在")
    keys = [key for asset in project.assets for key in (asset.key, asset.thumb_key) if key]
    await db.delete(project)
    await db.commit()
    # 对象在提交之后删除：先删对象而后提交失败的话，记录还在、文件已经没了。
    # 配音、Manim 片段、成片与导出封面可能被别的项目引用（复制项目时共享 key），不在这里动。
    for key in keys:
        try:
            await asyncio.to_thread(get_storage().delete, key)
        except Exception:
            logger.warning("删除项目 %s 的素材对象失败：%s", project_id, key, exc_info=True)


def _copy_shot(source: Shot, *, order_index: int, scene_version: int = 0) -> Shot:
    """分镜的副本：脚本字段、布局、状态与配音引用一并带上，场景由调用方在拿到新 id 之后改写。

    版本历史不跟着复制（新分镜从自己的一版开始），项目复制时由调用方逐条搬过去并沿用版本号。
    """
    return Shot(
        order_index=order_index,
        title=source.title,
        narration=source.narration,
        visual=source.visual,
        key_message=source.key_message,
        transition=source.transition,
        components=copy.deepcopy(source.components),
        duration=source.duration,
        layout=copy.deepcopy(source.layout),
        locked_elements=copy.deepcopy(source.locked_elements),
        scene_version=scene_version,
        dsl_status=source.dsl_status,
        dsl_errors=copy.deepcopy(source.dsl_errors),
        audio_key=source.audio_key,
        audio_duration=source.audio_duration,
        voice=source.voice,
        voice_style=source.voice_style,
        voice_rate=source.voice_rate,
        subtitles=copy.deepcopy(source.subtitles),
        narration_cues=copy.deepcopy(source.narration_cues),
    )


async def duplicate_project(db, project_id: str) -> Project:
    """复制项目：策划、样式、封面、素材、分镜（含场景、配音引用、字幕）与版本历史一并带上。

    副本的分镜是独立的新记录：场景里的 scene_id / narration_ref 改写成新分镜 id，
    之后在副本上的修改不会影响原项目。配音与 Manim 片段按对象 key 引用同一份存储，不重复上传；
    素材则在服务端复制成副本自己的对象——删除原项目时会连带删掉它的素材，不能让副本跟着断链。
    """
    stmt = (
        select(Project)
        .where(Project.id == project_id)
        .options(
            selectinload(Project.shots).selectinload(Shot.versions),
            selectinload(Project.assets),
        )
    )
    source = (await db.execute(stmt)).scalar_one_or_none()
    if source is None:
        raise NotFoundError("项目不存在")

    # id 在这里就定下来：素材的对象 key 以副本的项目 id 为目录，不必为了拿 id 提前 flush
    # （flush 之后集合变成未加载状态，append 会触发 async 会话里不允许的隐式懒加载）。
    clone_project = Project(
        id=str(uuid.uuid4()),
        name=f"{source.name} 副本",
        topic=source.topic,
        audience=source.audience,
        source_kind=source.source_kind,
        source_content=source.source_content,
        brief=copy.deepcopy(source.brief),
        description=source.description,
        plan=copy.deepcopy(source.plan),
        llm_provider=source.llm_provider,
        style_preset=copy.deepcopy(source.style_preset),
        subtitle_style=copy.deepcopy(source.subtitle_style),
        music=copy.deepcopy(source.music),
        template_key=source.template_key,
        narrative_pattern=source.narrative_pattern,
        publish_copy=copy.deepcopy(source.publish_copy),
        settings=copy.deepcopy(source.settings),
        cover_key=source.cover_key,
        duration=source.duration,
        status=source.status,
    )
    db.add(clone_project)
    asset_map = await _copy_assets(clone_project, source.assets)
    # 背景音乐引用的是音频素材的对象 key：换成副本自己的那份，删原项目不会让副本断链。
    if clone_project.music and clone_project.music.get("key") in asset_map:
        clone_project.music = {
            **clone_project.music,
            "key": asset_map[clone_project.music["key"]],
        }
    # 封面若是某张素材（或它的缩略图），跟着指向副本自己的那份。
    clone_project.cover_key = asset_map.get(source.cover_key or "", source.cover_key)
    for src in sorted(source.shots, key=lambda item: item.order_index):
        clone = _copy_shot(src, order_index=src.order_index, scene_version=src.scene_version)
        clone_project.shots.append(clone)
        await db.flush()
        if src.scene:
            clone.scene = _rebind_scene(copy.deepcopy(src.scene), clone.id, asset_map)
        for version in src.versions:
            db.add(
                SceneVersion(
                    shot_id=clone.id,
                    version=version.version,
                    scene=_rebind_scene(copy.deepcopy(version.scene), clone.id, asset_map),
                    source=version.source,
                    issues=copy.deepcopy(version.issues),
                    layout=copy.deepcopy(version.layout),
                    note=version.note,
                )
            )
    await db.commit()
    return await get_project(db, clone_project.id, with_shots=True)


async def _copy_assets(clone: Project, assets) -> dict[str, str]:
    """把源项目的素材复制成副本自己的对象与记录，返回 旧 key → 新 key（含缩略图）。"""
    mapping: dict[str, str] = {}
    storage = get_storage()
    for asset in assets:
        key = asset_key(clone.id, uuid.uuid4().hex[:12], asset.name)
        thumb_key = thumb_key_for(key) if asset.thumb_key else None
        await asyncio.to_thread(storage.copy, asset.key, key)
        if asset.thumb_key and thumb_key:
            await asyncio.to_thread(storage.copy, asset.thumb_key, thumb_key)
        mapping[asset.key] = key
        if asset.thumb_key and thumb_key:
            mapping[asset.thumb_key] = thumb_key
        clone.assets.append(
            Asset(
                project_id=clone.id,
                kind=asset.kind,
                name=asset.name,
                key=key,
                thumb_key=thumb_key,
                content_type=asset.content_type,
                size=asset.size,
                width=asset.width,
                height=asset.height,
                duration=asset.duration,
            )
        )
    return mapping


def _rebind_scene(scene: dict, shot_id: str, asset_map: dict[str, str] | None = None) -> dict:
    """让复制出来的场景指向新的分镜 id；给了素材映射时，把引用的素材换成副本自己的那份。"""
    rebound = {**scene, "scene_id": shot_id, "narration_ref": shot_id}
    if not asset_map:
        return rebound

    def remap(src) -> str:
        if is_media_ref(src) and media_key(src) in asset_map:
            return MEDIA_SCHEME + asset_map[media_key(src)]
        return src

    elements = [
        {
            **element,
            "props": {
                **element.get("props", {}),
                "src": remap(element.get("props", {}).get("src")),
            },
        }
        if isinstance(element, dict) and element.get("type") in ("image", "video")
        else element
        for element in rebound.get("elements") or []
    ]
    return {**rebound, "elements": elements}


async def resolve_template(db, template_key: str | None) -> dict | None:
    """模板 key → 传给导演的说明（内置 key 或 "custom:<id>"）；没有时为 None。"""
    from app.core.templates import CONTENT_TEMPLATES

    if not template_key:
        return None
    if template_key.startswith("custom:"):
        custom = await db.scalar(
            select(ContentTemplate).where(
                ContentTemplate.id == template_key.removeprefix("custom:")
            )
        )
        if custom is None:
            return None
        return {
            "label": custom.name,
            "structure": custom.structure,
            "hook": custom.hook or "",
            "hint": custom.hint or "",
        }
    spec = CONTENT_TEMPLATES.get(template_key)
    if spec is None:
        return None
    return {
        "label": spec.label,
        "structure": list(spec.structure),
        "hook": spec.hook,
        "hint": spec.hint,
    }


async def review_project(db, project_id: str) -> dict:
    """技术内容审核（PRD §5.2.5）：审整份脚本，返回 error / warning / suggestion 分级问题。

    结果即时计算不落库（与导出前检查同口径）；error 级问题在生成分镜时由
    generate_storyboard 阻止（用户确认忽略后放行）。
    """
    project = await get_project(db, project_id, with_shots=True)
    if not project.shots:
        raise ValueError("还没有分镜脚本，请先生成脚本")
    director = Director(get_llm())
    shots = sorted(project.shots, key=lambda item: item.order_index)
    issues = await _review_shots(director, project, list(enumerate(shots)))
    return {
        "issues": [issue.as_dict() for issue in issues],
        "counts": review_counts(issues),
        "llm_provider": director.provider,
    }


async def _review_shots(
    director: Director, project: Project, targets: list[tuple[int, Shot]]
) -> list[ReviewIssue]:
    """把待生成的镜头转成审核输入：index 用它在整条脚本里的顺序（前端按镜头号提示）。"""
    return await director.review_script(
        topic=project.topic,
        shots=[
            {
                "index": index,
                "title": shot.title,
                "narration": shot.narration,
                "visual": shot.visual,
                "key_message": shot.key_message,
            }
            for index, shot in targets
        ],
    )


async def generate_publish_copy(db, project_id: str) -> Project:
    """AI 生成发布文案（PRD §5.8.5）：标题、正文与话题标签，存到项目上供编辑。"""
    project = await get_project(db, project_id, with_shots=True)
    if project.status != "exported":
        raise ValueError("还没有导出过的项目不生成发布文案；先导出成片")
    director = Director(get_llm())
    shots = sorted(project.shots, key=lambda item: item.order_index)
    copy = await director.publish_copy(
        topic=project.topic,
        plan=project.plan or {},
        narrations=[shot.narration for shot in shots],
    )
    copy["warnings"] = banned_word_hits(" ".join([copy["title"], copy["description"]]))
    project.publish_copy = copy
    await db.commit()
    await db.refresh(project)
    return project


async def set_project_cover(db, project_id: str, *, at: float, title: str | None) -> Project:
    """从最后一次成功导出的成片取任意一帧做封面，可叠加标题（PRD §5.8.5）。"""
    import uuid as uuid_module

    project = await get_project(db, project_id)
    job = await db.scalar(
        select(RenderJob)
        .where(RenderJob.project_id == project.id, RenderJob.status == "succeeded")
        .order_by(RenderJob.created_at.desc())
    )
    if job is None or not job.output_key:
        raise ValueError("还没有成功导出的成片，无法选封面；请先导出 MP4")
    local = render_service.renders_root() / "projects" / project.id / f"{job.id}.mp4"
    if not local.exists():
        # 本地缓存被清理过：从对象存储取回。
        local.parent.mkdir(parents=True, exist_ok=True)
        local.write_bytes(get_storage().get_bytes(job.output_key))
    frame = render_service.extract_cover(
        local, local.with_suffix(f".frame-{uuid_module.uuid4().hex[:6]}.jpg"), at=at
    )
    if title and title.strip():
        try:
            render_service.overlay_cover_title(frame, title.strip()[:40], frame)
        except render_service.RenderError as error:
            logger.warning("封面标题叠加降级为不加标题：%s", error)
    cover_key = f"covers/{project.id}/{uuid_module.uuid4().hex}.jpg"
    get_storage().put_file(cover_key, frame, content_type="image/jpeg")
    project.cover_key = cover_key
    await db.commit()
    await db.refresh(project)
    return project


async def publish_spec(db, project_id: str, platform: str) -> dict:
    """发布规格检查（PRD §5.8.5）：按目标平台校验最后一次成片的时长 / 分辨率 / 码率。"""
    import tempfile

    project = await get_project(db, project_id)
    job = await db.scalar(
        select(RenderJob)
        .where(RenderJob.project_id == project.id, RenderJob.status == "succeeded")
        .order_by(RenderJob.created_at.desc())
    )
    if job is None or not job.output_key:
        raise ValueError("还没有成功导出的成片；请先导出 MP4")
    local = render_service.renders_root() / "projects" / project.id / f"{job.id}.mp4"
    if not local.exists():
        with tempfile.TemporaryDirectory() as tmp:
            local = Path(tmp) / "final.mp4"
            local.write_bytes(get_storage().get_bytes(job.output_key))
            probe = render_service.probe_video(local)
    else:
        probe = render_service.probe_video(local)
    duration = float((probe.get("format") or {}).get("duration") or 0)
    width = height = 0
    for stream in probe.get("streams") or []:
        if stream.get("codec_type") == "video":
            width, height = int(stream.get("width") or 0), int(stream.get("height") or 0)
            break
    bit_rate = (probe.get("format") or {}).get("bit_rate")
    bitrate_mbps = float(bit_rate) / 1_000_000 if bit_rate else None
    from app.core.publish import PLATFORM_SPECS, banned_word_hits, spec_check

    spec = PLATFORM_SPECS.get(platform) or PLATFORM_SPECS["auto"]
    problems = spec_check(
        platform=spec.key, duration=duration, width=width, height=height, bitrate_mbps=bitrate_mbps
    )
    copy = project.publish_copy or {}
    return {
        "platform": spec.key,
        "label": spec.label,
        "duration": duration,
        "width": width,
        "height": height,
        "bitrateMbps": round(bitrate_mbps, 2) if bitrate_mbps is not None else None,
        "problems": problems,
        "copyWarnings": banned_word_hits(
            " ".join([str(copy.get("title") or ""), str(copy.get("description") or "")])
        ),
    }


async def run_export_checks(db, project_id: str) -> list[dict]:
    """导出前检查（PRD §5.8.4）：静态问题逐镜列出，外加不完整的渲染任务残留。"""
    from app.core.export_checks import CheckIssue, ShotSnapshot
    from app.core.export_checks import run_export_checks as run_checks

    project = await get_project(db, project_id, with_shots=True)
    shots = sorted(project.shots, key=lambda item: item.order_index)
    issues = run_checks([ShotSnapshot.from_shot(shot) for shot in shots])
    # 不完整的渲染任务：有失败的任务时提示可重新导出（PRD §5.8.3）。
    failed_jobs = (
        await db.execute(
            select(RenderJob).where(
                RenderJob.project_id == project.id, RenderJob.status == "failed"
            )
        )
    ).scalars()
    failed = list(failed_jobs)
    if failed:
        issues.append(
            CheckIssue(
                level="warning",
                code="failed_jobs",
                message=(
                    f"项目有 {len(failed)} 个失败的导出任务，可重新导出"
                    "（已成功的分镜片段有缓存，不会重渲）"
                ),
            )
        )
    return [issue.as_dict() for issue in issues]


async def render_shot_clip(db, shot_id: str) -> dict:
    """单独渲染一个分镜成 MP4（PRD §5.8.2 场景预览）。

    产物按内容哈希缓存：场景、字幕或配音没变就不重复渲染（PRD §5.8.3）。
    返回可用于播放 / 下载的相对 URL。
    """
    import hashlib

    shot = await get_shot(db, shot_id)
    if not shot.scene or shot.dsl_status != "ok":
        raise ValueError("这个分镜还没有生成好的场景，请先生成分镜场景")
    if not shot.audio_key:
        raise ValueError("这个分镜还没有配音，请先配音再渲染")

    audio_path = await read_shot_audio(shot, render_service.renders_root() / "tmp" / "audio")
    audio_bytes = audio_path.read_bytes()
    render_service.install_media_for_render(shot.scene)
    project = await get_project(db, shot.project_id)
    subtitles = shot.subtitles or []
    subtitle_style = project.subtitle_style or None
    props = {
        "scene": shot.scene,
        "audioSrc": render_service.install_audio_for_render(shot.id, audio_bytes),
        "subtitles": subtitles,
        "narrationCues": shot.narration_cues or [],
        "subtitleStyle": subtitle_style,
    }
    digest = hashlib.sha256(
        json.dumps(
            {
                "scene": shot.scene,
                "subtitles": subtitles,
                "subtitleStyle": subtitle_style,
                "narrationCues": shot.narration_cues or [],
                "audio": hashlib.sha1(audio_bytes).hexdigest(),
                "pipeline": render_service.RENDER_PIPELINE_VERSION,
            },
            ensure_ascii=False,
            sort_keys=True,
        ).encode()
    ).hexdigest()[:24]
    out_path = render_service.shots_cache_dir() / f"{shot.id}-{digest}.mp4"
    cached = out_path.exists()
    if not cached:
        await asyncio.to_thread(render_service.render_scene, props, out_path)
    return {"url": f"/api/shots/{shot_id}/clip?digest={digest}", "cached": cached}


async def save_project_template(db, project_id: str, name: str) -> ContentTemplate:
    """把项目的策划结构另存为自定义内容模板（PRD §6：模板可修改、可另存）。"""
    from app.core.templates import is_valid_structure

    project = await get_project(db, project_id)
    plan = project.plan or {}
    structure = [str(item.get("title") or "").strip() for item in plan.get("outline") or []]
    structure = [step for step in structure if step]
    if not is_valid_structure(structure):
        raise ValueError(
            "项目还没有可另存的大纲结构（至少 2 个段落的 outline），请先生成或编辑策划"
        )
    template = ContentTemplate(
        name=name.strip()[:60] or "自定义模板",
        structure=structure,
        hook=str(plan.get("hook") or "")[:200] or None,
        hint=str(plan.get("narrative_logic") or "")[:400] or None,
    )
    db.add(template)
    await db.commit()
    await db.refresh(template)
    return template


async def list_templates(db) -> dict:
    """内置 + 自定义的内容模板（PRD §6）。"""
    from app.core.templates import CONTENT_TEMPLATES

    builtin = [
        {
            "key": spec.key,
            "label": spec.label,
            "structure": list(spec.structure),
            "hook": spec.hook,
            "hint": spec.hint,
            "use": spec.use,
            "custom": False,
        }
        for spec in CONTENT_TEMPLATES.values()
    ]
    customs = [
        {
            "key": f"custom:{template.id}",
            "label": template.name,
            "structure": template.structure,
            "hook": template.hook,
            "hint": template.hint,
            "use": None,
            "custom": True,
            "created_at": template.created_at,
        }
        for template in (
            await db.execute(select(ContentTemplate).order_by(ContentTemplate.created_at.desc()))
        ).scalars()
    ]
    return {"builtin": builtin, "custom": customs}


async def delete_template(db, template_id: str) -> None:
    template = await db.scalar(select(ContentTemplate).where(ContentTemplate.id == template_id))
    if template is None:
        raise NotFoundError("自定义模板不存在")
    await db.delete(template)
    await db.commit()


async def generate_plan(
    db,
    project_id: str,
    *,
    section: str | None = None,
    target_duration: int | None = None,
) -> Project:
    """生成策划；给了 section 时只重新生成这一部分，其余保持用户已经确认的内容。

    项目选了内容模板（PRD §6）时把骨架交给导演：outline 按模板结构组织。
    """
    project = await get_project(db, project_id)
    director = Director(get_llm())
    template = await resolve_template(db, project.template_key)
    if section:
        if not project.plan:
            raise ValueError("还没有策划，请先生成完整策划")
        plan = await director.plan_section(
            section,
            topic=project.topic,
            audience=project.audience,
            plan=project.plan,
            template=template,
            narrative_pattern=project.narrative_pattern,
        )
    else:
        # 没指定时长时沿用已有策划的时长（重新生成不应该把用户定好的时长改掉），
        # 还没有策划时用创作要求里的预计时长。
        base = (
            target_duration
            or (project.plan or {}).get("target_duration")
            or (project.brief or {}).get("target_duration")
            or 60
        )
        plan = await director.plan(
            topic=project.topic,
            audience=project.audience,
            target_duration=base,
            brief=project.brief,
            source=_source_of(project),
            template=template,
            narrative_pattern=project.narrative_pattern,
        )
    project.plan = plan
    project.llm_provider = director.provider
    if project.status == "draft":
        project.status = "planned"
    await metrics_service.record(db, project_id=project.id, kind="plan_generated")
    await db.commit()
    await db.refresh(project)
    return project


async def generate_script(db, project_id: str) -> Project:
    project = await get_project(db, project_id, with_shots=True)
    director = Director(get_llm())
    # 还没有策划时按创作要求现起一份：预计时长、内容重点与表达方式都来自创作要求。
    brief_target = int((project.brief or {}).get("target_duration") or 60)
    plan = (
        normalize_plan(project.plan)
        if project.plan
        else await director.plan(
            topic=project.topic,
            audience=project.audience,
            target_duration=brief_target,
            brief=project.brief,
            source=_source_of(project),
        )
    )
    target = int(plan.get("target_duration") or 60)
    shots = await director.script(
        topic=project.topic,
        plan=plan,
        target_duration=target,
        brief=project.brief,
        source=_source_of(project),
        narrative_pattern=project.narrative_pattern,
    )

    # 重新生成脚本会替换全部分镜（含已有的场景与配音）。
    for shot in list(project.shots):
        project.shots.remove(shot)
    for index, item in enumerate(shots):
        project.shots.append(
            Shot(
                order_index=index,
                title=item["title"],
                narration=item["narration"],
                visual=item["visual"],
                key_message=item["key_message"],
                transition=item["transition"],
                duration=item["duration"],
                components=item["components"],
                dsl_status="none",
            )
        )
    project.plan = plan
    project.llm_provider = director.provider
    project.status = "scripted"
    await metrics_service.record(
        db, project_id=project.id, kind="script_generated", value=len(shots)
    )
    await db.flush()
    await refresh_project_duration(db, project.id)
    await db.commit()
    await db.refresh(project)
    return project


def _project_canvas(project: Project) -> dict:
    """项目的画布（由创作要求里的输出比例决定）：全片每个场景都用它。"""
    settings = project.settings or {}
    return {"width": settings.get("width"), "height": settings.get("height")}


def _scene_payload(project: Project, shot: Shot, *, index: int, total: int) -> dict:
    """生成一个镜头的场景时交给导演的信息：脚本字段、它在全片里的位置，与组合优先检索。

    检索（PRD §5.4）：命中场景模板时带 template_hint——导演优先按模板骨架套用，
    参数按本镜头内容替换；没命中就走组件 / 原型组合路径。脚本点名要 Manim 片段
    （components 带 video / manim）时不套模板：视频片段是模板表达不了的具体形态。
    """
    components = shot.components or []
    wants_video = any(item in ("video", "manim") for item in components)
    template = (
        match_template(
            {
                "title": shot.title,
                "narration": shot.narration,
                "visual": shot.visual,
                "key_message": shot.key_message,
                "components": components,
            }
        )
        if not wants_video
        else None
    )
    return dict(
        shot_id=shot.id,
        shot_title=shot.title,
        narration=shot.narration,
        visual=shot.visual,
        duration=shot.duration,
        key_message=shot.key_message,
        components=shot.components or [],
        index=index,
        total=total,
        topic=project.topic,
        style=project.style_preset,
        canvas=_project_canvas(project),
        template_hint=template_hint_payload(template) if template else None,
    )


async def _store_generated_scene(db, shot: Shot, result, *, note: str | None = None) -> None:
    """把一次场景生成的结果写回这一个分镜。

    成功：带 manim 的视频元素在这里渲染并回填 src（单个片段失败只记录警告，不影响这个分镜）；
    脚本给这个镜头的转场写进场景——渲染与导出按 scene.transition 取，不让模型自己决定。
    失败：保留上一个可用版本，只记录错误（PRD §13「失败可恢复」）。
    """
    if result.success:
        scene, media_warnings = await manim_service.prepare_scene_media(
            apply_transition(result.scene, shot.transition)
        )
        shot.scene = scene
        shot.layout = result.layout
        shot.dsl_status = "ok"
        shot.dsl_errors = media_warnings or None
        record_scene_version(db, shot, source="ai", note=note)
        # 质量指标（PRD §12）：value 记这次生成用了几次尝试（1 = 一次通过）。
        await metrics_service.record(
            db,
            project_id=shot.project_id,
            kind="scene_generated",
            shot_id=shot.id,
            value=result.attempts,
        )
    else:
        shot.dsl_status = "ok" if shot.scene else "error"
        shot.dsl_errors = [issue.as_dict() for issue in result.issues]
        logger.warning(
            "分镜 %s 的场景生成失败：%s", shot.id, [i.message for i in result.issues][:3]
        )


async def generate_storyboard(
    db, project_id: str, *, regenerate: bool = False, confirm_review_errors: bool = False
) -> Project:
    project = await get_project(db, project_id, with_shots=True)
    if not project.shots:
        raise ValueError("还没有分镜脚本，请先生成脚本")
    director = Director(get_llm())

    targets = [
        (index, shot)
        for index, shot in enumerate(project.shots)
        if regenerate or shot.dsl_status != "ok" or not shot.scene
    ]

    # 技术内容审核（PRD §5.2.5）：首次生成场景之前审脚本，error 级问题阻塞，用户确认忽略才放行。
    # regenerate 不再审：旁白没变（已生成过场景说明过了这道关口）；没有要生成的镜头时也不审。
    if targets and not regenerate:
        issues = await _review_shots(director, project, targets)
        if has_errors(issues) and not confirm_review_errors:
            raise ReviewBlockedError(issues)

    # LLM 调用并发执行（限 3 路），结果再顺序写库：AsyncSession 不能跨任务并发使用。
    semaphore = asyncio.Semaphore(get_settings().llm_concurrency)

    async def generate(index: int, shot: Shot):
        async with semaphore:
            return await director.scene(
                **_scene_payload(project, shot, index=index, total=len(project.shots))
            )

    results = await asyncio.gather(*(generate(index, shot) for index, shot in targets))

    for (_, shot), result in zip(targets, results, strict=True):
        await _store_generated_scene(db, shot, result)
        await db.commit()

    project.llm_provider = director.provider
    if all(shot.dsl_status == "ok" for shot in project.shots):
        project.status = "storyboarded"
    await metrics_service.record(
        db,
        project_id=project.id,
        kind="storyboard_generated",
        value=sum(1 for shot in project.shots if shot.dsl_status == "ok"),
    )
    await db.commit()
    await db.refresh(project)
    return project


async def regenerate_shot(db, shot_id: str) -> Shot:
    """只重新生成这一个镜头的场景，其余镜头（包括已经完成的）一律不动（PRD §5.2.4）。

    旁白、画面描述等脚本字段不变；上一版场景留在版本历史里，可以恢复。
    """
    shot = await get_shot(db, shot_id)
    project = await get_project(db, shot.project_id, with_shots=True)
    ordered = sorted(project.shots, key=lambda item: item.order_index)
    index = next(i for i, item in enumerate(ordered) if item.id == shot.id)
    director = Director(get_llm())
    result = await director.scene(**_scene_payload(project, shot, index=index, total=len(ordered)))
    await _store_generated_scene(db, shot, result, note="重新生成这一镜")
    project.llm_provider = director.provider
    await db.commit()
    if not result.success:
        # 上一版场景原样保留（已经提交）。单镜重新生成是一次明确的操作：没生成出来要告诉调用方原因，
        # 不能因为还留着旧场景就被当成成功。
        raise SceneValidationError(result.issues)
    await db.refresh(shot)
    return shot


async def generate_tts(
    db, project_id: str, voice: str | None, style: str | None = None, rate: int | None = None
) -> Project:
    """给全部分镜配音。参数传给每一镜；不传时各镜沿用自己上次配音的取值。

    叙事留白（PRD §5.7.4）按内容模板声明的节拍：第一镜旁白前留 lead_in，末镜音频后
    收束 outro——开场画面先建立、结尾有呼吸，旁白不塞满每一秒。
    """
    project = await get_project(db, project_id, with_shots=True)
    beats = _project_beats(project)
    ordered = sorted(project.shots, key=lambda item: item.order_index)
    total = len(ordered)
    for index, shot in enumerate(ordered):
        if not shot.narration.strip():
            continue
        lead, tail = silence_for_shot(beats, index, total)
        await synthesize_shot(
            shot,
            voice=voice,
            style=style,
            rate=rate,
            beats=(lead, tail),
            word_offset=lead,
        )
        await db.commit()
    await metrics_service.record(db, project_id=project.id, kind="tts_generated")
    # 配音可能把分镜拉长到不短于音频：项目总时长跟着更新。
    await refresh_project_duration(db, project.id)
    await db.commit()
    await db.refresh(project)
    return project


def _project_beats(project: Project) -> tuple[float, float]:
    """项目的叙事留白节拍（lead_in, outro）：内置模板按声明；自定义模板没有声明就没有留白。"""
    from app.core.templates import CONTENT_TEMPLATES

    key = project.template_key
    if not key or key.startswith("custom:"):
        return (0.0, 0.0)
    spec = CONTENT_TEMPLATES.get(key)
    if spec is None:
        return (0.0, 0.0)
    return (spec.lead_in, spec.outro)


async def create_export_job(db, project_id: str) -> RenderJob:
    project = await get_project(db, project_id, with_shots=True)
    if not any(shot.scene and shot.dsl_status == "ok" for shot in project.shots):
        raise ValueError("没有可渲染的分镜，请先生成分镜场景")
    job = RenderJob(project_id=project.id, status="pending")
    db.add(job)
    await db.commit()
    await db.refresh(job)

    from app.workers.tasks.export import export_project

    export_project.delay(job.id)
    return job


# ---------------------------------------------------------------------------
# Shot
# ---------------------------------------------------------------------------


async def add_shot(db, project_id: str, data: ShotCreate) -> Shot:
    project = await get_project(db, project_id, with_shots=True)
    shots = sorted(project.shots, key=lambda s: s.order_index)
    position = len(shots)
    if data.after_shot_id:
        ids = [shot.id for shot in shots]
        if data.after_shot_id in ids:
            position = ids.index(data.after_shot_id) + 1
    shot = Shot(
        order_index=position,
        title=data.title,
        narration=data.narration,
        visual=data.visual,
        duration=data.duration,
    )
    project.shots.append(shot)
    await db.flush()
    ordered = [*shots[:position], shot, *shots[position:]]
    for index, item in enumerate(ordered):
        item.order_index = index
    await refresh_project_duration(db, project.id)
    await db.commit()
    await db.refresh(shot)
    return shot


async def update_shot(db, shot_id: str, data: ShotUpdate) -> Shot:
    shot = await get_shot(db, shot_id)
    changes = data.model_dump(exclude_unset=True)

    scene_changed = False
    # 只有旁白真正变化时才让旧配音/字幕失效（自动保存可能发送未变化的全量字段）。
    narration_changed = "narration" in changes and changes["narration"] != shot.narration
    previous_scene = shot.scene
    if "scene" in changes and changes["scene"] is not None:
        validation: SceneValidation = validate_scene(changes["scene"])
        if not validation.success:
            raise SceneValidationError(validation.issues)
        # manim 片段按参数哈希缓存：参数没变的 video 元素在这里直接命中，不会重复渲染。
        scene, media_warnings = await manim_service.prepare_scene_media(validation.scene)
        shot.scene = scene
        shot.dsl_status = "ok"
        shot.dsl_errors = media_warnings or None
        scene_changed = True

    if "layout" in changes:
        if changes["layout"] is None:
            shot.layout = None
        else:
            layout_validation = validate_layout(changes["layout"])
            if not layout_validation.success:
                raise SceneValidationError(layout_validation.issues)
            shot.layout = layout_validation.scene

    if "locked_elements" in changes:
        shot.locked_elements = list(
            dict.fromkeys(str(item) for item in (changes["locked_elements"] or []))
        )

    for key in (
        "title",
        "narration",
        "visual",
        "key_message",
        "components",
        "duration",
        "subtitles",
    ):
        if key in changes:
            setattr(shot, key, changes[key])

    if "transition" in changes:
        shot.transition = changes["transition"]
        # 场景里的转场跟着镜头走：两处只认 shot.transition，工作台改一处即可。
        if shot.scene and shot.transition:
            shot.scene = apply_transition(shot.scene, shot.transition)
            scene_changed = True

    if narration_changed:
        _invalidate_audio(shot)

    _sync_scene_duration(shot)
    # 工作台的自动保存总是提交全量字段：场景内容没变（只改了旁白、标题……）就不记版本，
    # 否则版本列表里会混进一串内容相同的「手动编辑」。
    if scene_changed and shot.scene != previous_scene:
        record_scene_version(db, shot, **_version_origin(data))
    await refresh_project_duration(db, shot.project_id)
    await db.commit()
    await db.refresh(shot)
    return shot


async def delete_shot(db, shot_id: str) -> None:
    shot = await get_shot(db, shot_id)
    project = await get_project(db, shot.project_id, with_shots=True)
    project.shots.remove(shot)
    await db.flush()
    _reindex(project)
    await refresh_project_duration(db, project.id)
    await db.commit()


async def _reload_project(db, project_id: str) -> Project:
    """增删分镜之后从库里重新载入项目。

    内存里的分镜集合是追加时的顺序，身份映射里已有的项目也不会因为再查一次就重载集合；
    populate_existing 让这次查询把集合按 order_index 重新装进来，接口才能按顺序返回。
    调用点都在 commit 之后，内存里没有未保存的改动。
    """
    stmt = (
        select(Project)
        .where(Project.id == project_id)
        .options(selectinload(Project.shots))
        .execution_options(populate_existing=True)
    )
    return (await db.execute(stmt)).scalar_one()


async def duplicate_shot(db, shot_id: str) -> Project:
    """复制镜头：紧跟在原镜头后面插入一份副本，内容、场景与配音引用一并带上。"""
    source = await get_shot(db, shot_id)
    project = await get_project(db, source.project_id, with_shots=True)
    shots = sorted(project.shots, key=lambda item: item.order_index)
    position = next(i for i, item in enumerate(shots) if item.id == source.id) + 1

    clone = _copy_shot(source, order_index=position)
    project.shots.append(clone)
    await db.flush()
    if source.scene:
        clone.scene = _rebind_scene(copy.deepcopy(source.scene), clone.id)
        record_scene_version(db, clone, source="duplicate", note=f"复制自「{source.title}」")
    for index, item in enumerate([*shots[:position], clone, *shots[position:]]):
        item.order_index = index
    await refresh_project_duration(db, project.id)
    await db.commit()
    return await _reload_project(db, project.id)


_SENTENCE_END = re.compile(r"[。！？!?；;，,、\n]")


def _title_from_narration(text: str, limit: int = 20) -> str:
    """拆出来的镜头用旁白的开头当标题：取到第一个标点为止。"""
    head = _SENTENCE_END.split(text.strip(), maxsplit=1)[0].strip()
    return head[:limit] or "未命名分镜"


def _compact(text: str) -> str:
    return "".join(text.split())


async def split_shot(db, shot_id: str, parts: list[str]) -> Project:
    """把一个镜头按旁白拆成几个。

    第一段留在原镜头上——场景、布局与版本历史都保留，只是旁白变短；其余各段是紧跟其后的
    新镜头，带着原来的画面描述与知识点，场景待生成。旁白变了，配音与字幕按既有规则失效。
    """
    shot = await get_shot(db, shot_id)
    project = await get_project(db, shot.project_id, with_shots=True)
    pieces = [part.strip() for part in parts]
    if any(not piece for piece in pieces):
        raise ValueError("拆分后的每一段旁白都不能为空")
    if _compact("".join(pieces)) != _compact(shot.narration):
        raise ValueError("拆分只是把旁白分开：各段拼起来必须与原旁白一致，改内容请在拆分之后编辑")

    total_chars = max(1, len(_compact(shot.narration)))

    def share(piece: str) -> float:
        """时长按字数占比分摊，每段至少 2 秒。"""
        return max(2.0, round(float(shot.duration) * len(_compact(piece)) / total_chars, 2))

    shots = sorted(project.shots, key=lambda item: item.order_index)
    position = next(i for i, item in enumerate(shots) if item.id == shot.id)

    created: list[Shot] = []
    for offset, piece in enumerate(pieces[1:], start=1):
        new = Shot(
            order_index=position + 1 + offset,
            title=_title_from_narration(piece),
            narration=piece,
            visual=shot.visual,
            key_message=shot.key_message,
            transition=shot.transition,
            components=copy.deepcopy(shot.components),
            duration=share(piece),
        )
        project.shots.append(new)
        created.append(new)

    shot.narration = pieces[0]
    shot.duration = share(pieces[0])
    _invalidate_audio(shot)
    _sync_scene_duration(shot)
    if shot.scene:
        record_scene_version(
            db, shot, source="split", note=f"拆分：这一镜保留第 1 段，另分出 {len(created)} 个镜头"
        )
    await db.flush()
    for index, item in enumerate([*shots[: position + 1], *created, *shots[position + 1 :]]):
        item.order_index = index
    await refresh_project_duration(db, project.id)
    await db.commit()
    return await _reload_project(db, project.id)


async def merge_shots(db, project_id: str, shot_ids: list[str]) -> Project:
    """合并相邻的几个镜头。

    第一个镜头保留——标题、入场转场、场景、布局与版本历史都是它的；旁白、画面描述与知识点
    按顺序并进来，时长取各镜之和，建议的动画类型去重合并。旁白变了，配音与字幕失效。
    """
    project = await get_project(db, project_id, with_shots=True)
    shots = sorted(project.shots, key=lambda item: item.order_index)
    order = [item.id for item in shots]
    ids = list(dict.fromkeys(shot_ids))
    if len(ids) < 2 or any(shot_id not in order for shot_id in ids):
        raise ValueError("要合并的镜头不存在")
    positions = [order.index(shot_id) for shot_id in ids]
    if positions != list(range(positions[0], positions[0] + len(ids))):
        raise ValueError("只能合并相邻的镜头，请按顺序选择")

    by_id = {item.id: item for item in shots}
    first = by_id[ids[0]]
    others = [by_id[shot_id] for shot_id in ids[1:]]
    group = [first, *others]

    def joined(values: list[str | None], separator: str) -> str | None:
        lines = [value.strip() for value in values if value and value.strip()]
        return separator.join(dict.fromkeys(lines)) or None

    first.narration = joined([item.narration for item in group], "\n") or ""
    first.visual = joined([item.visual for item in group], "\n") or ""
    first.key_message = joined([item.key_message for item in group], "；")
    first.components = list(dict.fromkeys(c for item in group for c in (item.components or [])))
    first.duration = round(sum(float(item.duration) for item in group), 2)
    _invalidate_audio(first)
    _sync_scene_duration(first)
    if first.scene:
        record_scene_version(
            db,
            first,
            source="merge",
            note="合并：" + "、".join(f"「{item.title}」" for item in others),
        )
    for item in others:
        project.shots.remove(item)
    await db.flush()
    _reindex(project)
    await refresh_project_duration(db, project.id)
    await db.commit()
    return await _reload_project(db, project.id)


async def reorder_shots(db, project_id: str, order: list[str]) -> Project:
    project = await get_project(db, project_id, with_shots=True)
    by_id = {shot.id: shot for shot in project.shots}
    if set(order) != set(by_id):
        raise ValueError("order 必须包含且仅包含项目的全部分镜 id")
    for index, shot_id in enumerate(order):
        by_id[shot_id].order_index = index
    await db.commit()
    await db.refresh(project)
    return project


def _apply_locked_elements(old_scene: dict, new_scene: dict, locked_ids: set[str]) -> dict:
    """把用户锁定的元素及其动画从旧场景原样带回新场景。"""
    if not locked_ids:
        return new_scene
    old_by_id = {
        str(element.get("id")): element
        for element in old_scene.get("elements", [])
        if isinstance(element, dict)
    }
    elements: list[dict] = []
    seen: set[str] = set()
    for element in new_scene.get("elements", []):
        if not isinstance(element, dict):
            continue
        element_id = str(element.get("id"))
        if element_id in locked_ids and element_id in old_by_id:
            elements.append(copy.deepcopy(old_by_id[element_id]))
        else:
            elements.append(element)
        seen.add(element_id)
    for element_id, element in old_by_id.items():
        if element_id in locked_ids and element_id not in seen:
            elements.append(copy.deepcopy(element))

    animations = [
        animation
        for animation in new_scene.get("animations", [])
        if isinstance(animation, dict) and str(animation.get("target")) not in locked_ids
    ]
    animations.extend(
        copy.deepcopy(animation)
        for animation in old_scene.get("animations", [])
        if isinstance(animation, dict) and str(animation.get("target")) in locked_ids
    )
    return {**new_scene, "elements": elements, "animations": animations}


async def ai_edit_scene(db, shot_id: str, instruction: str) -> tuple[Shot, list[SceneIssue]]:
    """返回 (分镜, 错误列表)。失败时保留原场景，只记录错误。"""
    shot = await get_shot(db, shot_id)
    if not shot.scene:
        raise ValueError("该分镜还没有场景，请先生成分镜")
    locked = {str(item) for item in (shot.locked_elements or [])}
    director = Director(get_llm())
    result = await director.edit_scene(
        scene=shot.scene,
        instruction=instruction,
        shot_id=shot.id,
        shot_title=shot.title,
        duration=shot.duration,
        locked_elements=sorted(locked),
    )
    if not result.success:
        shot.dsl_errors = [issue.as_dict() for issue in result.issues]
        await db.commit()
        await db.refresh(shot)
        return shot, result.issues
    scene_before, layout_before = shot.scene, shot.layout
    merged = _apply_locked_elements(shot.scene, result.scene, locked)
    # 锁定元素回填后仍必须是合法 Scene；不合法则退回未加锁的 AI 结果。
    revalidation = validate_scene(merged)
    final = revalidation.scene if revalidation.success else result.scene
    scene, media_warnings = await manim_service.prepare_scene_media(final)
    shot.scene = scene
    shot.layout = result.layout or shot.layout
    shot.dsl_status = "ok"
    shot.dsl_errors = media_warnings or None
    # AI 原样返回时不多出一条空历史；场景变了才记版本，并带上这次的指令作为说明。
    if shot.scene != scene_before or shot.layout != layout_before:
        record_scene_version(db, shot, source="ai_edit", note=instruction.strip()[:200])
        await metrics_service.record(
            db, project_id=shot.project_id, kind="ai_edit_succeeded", shot_id=shot.id
        )
    await db.commit()
    await db.refresh(shot)
    return shot, []


def _final_visible_frame(scene: dict, total: int, not_before: int) -> int:
    """完整构图帧：默认取末帧；若末帧正有元素处于淡出中途，改取最早那次淡出开始前的最后一帧。

    否则评审会把「正在退场」误判成内容缺失。在末帧之前就已结束的淡出是有意让元素消失，不调整；
    not_before 保证静帧仍按时间顺序排列。
    """
    last = total - 1
    end_time = last / render_service.RENDER_FPS
    fading = [
        float(animation["start"])
        for animation in scene.get("animations", [])
        if isinstance(animation, dict)
        and animation.get("type") == "fade_out"
        and float(animation["start"]) <= end_time <= float(animation["end"])
    ]
    if not fading:
        return last
    return max(not_before, min(last, math.floor(min(fading) * render_service.RENDER_FPS)))


async def _render_critique_frames(scene: dict, base_props: dict, tmp_dir: Path) -> list[StillFrame]:
    """按取帧比例渲染评审静帧。Remotion CLI 是阻塞子进程，放到线程里跑。"""
    # 候选场景里新加的 manim 片段要先渲染出来，静帧里才是真实画面而不是占位面板。
    scene, _ = await manim_service.prepare_scene_media(scene)
    render_service.install_media_for_render(scene)
    total = render_service.still_frame_count(scene)
    frames: list[StillFrame] = []
    last_sample = len(CRITIQUE_FRAME_RATIOS) - 1
    previous = 0
    for index, ratio in enumerate(CRITIQUE_FRAME_RATIOS):
        frame_index = min(
            total - 1, math.floor(float(scene["duration"]) * ratio * render_service.RENDER_FPS)
        )
        if index == last_sample:
            frame_index = _final_visible_frame(scene, total, not_before=previous)
        previous = frame_index
        path = tmp_dir / f"frame_{index}.png"
        await asyncio.to_thread(
            render_service.render_still, {**base_props, "scene": scene}, path, frame_index
        )
        frames.append(
            StillFrame(
                time=round(frame_index / render_service.RENDER_FPS, 3), png=path.read_bytes()
            )
        )
        # 相邻帧对（视觉自检升级，PRD 第三阶段）：中段采样点后紧跟一张 t+Δ 的帧，
        # 评审对比这两张就能看到「运动是否连续」而不是只能猜静态构图。
        if index == 1:
            pair_index = min(
                total - 1,
                math.floor(
                    float(scene["duration"])
                    * (ratio + CRITIQUE_PAIR_OFFSET)
                    * render_service.RENDER_FPS
                ),
            )
            pair_path = tmp_dir / f"frame_{index}_pair.png"
            await asyncio.to_thread(
                render_service.render_still, {**base_props, "scene": scene}, pair_path, pair_index
            )
            frames.append(
                StillFrame(
                    time=round(pair_index / render_service.RENDER_FPS, 3),
                    png=pair_path.read_bytes(),
                    role="pair_tail",
                )
            )
            frames[-2] = StillFrame(time=frames[-2].time, png=frames[-2].png, role="pair_head")
    return frames


def _refine_trace(result: RefineResult) -> list[dict]:
    """把评审回路的过程写进版本记录，便于追溯 AI 改了什么、为什么改。"""
    rounds = [
        {
            "round": item.index,
            "score_before": item.score_before,
            "applied": item.applied,
            "note": item.note,
            "issues": item.issues,
        }
        for item in result.rounds
    ]
    return [
        *rounds,
        {
            "final_score": result.final_score,
            "verdict": result.verdict,
            "issues": result.remaining_issues,
        },
    ]


async def ai_refine_shot(
    db, shot_id: str, *, max_rounds: int | None = None
) -> tuple[Shot, RefineResult]:
    """视觉自检回路：渲染静帧 → 多模态模型评审 → 按问题修改 → 复评，只保留评分更高的版本。

    返回 (分镜, 回路结果)。评分没有提高时保留原场景，不写版本记录。
    """
    shot = await get_shot(db, shot_id)
    if not shot.scene:
        raise ValueError("该分镜还没有场景，请先生成分镜")
    locked = {str(item) for item in (shot.locked_elements or [])}
    base_props = {"subtitles": shot.subtitles or [], "narrationCues": shot.narration_cues or []}
    tmp_dir = render_service.renders_root() / "tmp" / "refine" / f"{shot.id}-{uuid.uuid4().hex[:8]}"

    def accept(candidate: dict) -> dict:
        # 与 ai_edit_scene 相同的锁定语义：锁定元素及其动画原样带回。回填后不合法就拒绝该候选，
        # 而不是像 ai_edit 那样退回未加锁的结果——回路里保留原画面永远是安全的。
        merged = validate_scene(_apply_locked_elements(shot.scene, candidate, locked))
        if not merged.success:
            raise ValueError("修改与锁定的元素冲突")
        return merged.scene

    try:
        result = await Director(get_llm()).refine_scene(
            scene=shot.scene,
            shot_id=shot.id,
            shot_title=shot.title,
            narration=shot.narration,
            visual=shot.visual,
            duration=shot.duration,
            locked_elements=sorted(locked),
            render_frames=lambda candidate: _render_critique_frames(candidate, base_props, tmp_dir),
            accept=accept,
            max_rounds=max_rounds,
        )
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    if result.changed:
        scene, media_warnings = await manim_service.prepare_scene_media(result.scene)
        shot.scene = scene
        shot.layout = result.layout or shot.layout
        shot.dsl_status = "ok"
        shot.dsl_errors = media_warnings or None
        record_scene_version(db, shot, source="ai_refine", issues=_refine_trace(result))
    await db.commit()
    await db.refresh(shot)
    return shot, result


# ---------------------------------------------------------------------------
# 配音
# ---------------------------------------------------------------------------


@dataclass
class TtsArtifact:
    """一镜配音的可取消工作单元产物（I/O 全部完成后的结果）。落库由调用方执行：
    长任务的写库只发生在调度循环里，不被取消打断（设计 §4）。"""

    key: str
    audio_duration: float
    voice: str
    style: str | None
    rate: str
    subtitles: list[dict]
    narration_cues: list[dict]
    duration_needed: float


async def synthesize_shot_audio(
    shot: Shot,
    *,
    voice: str | None = None,
    style: str | None = None,
    rate: int | None = None,
    beats: tuple[float, float] | None = None,
    word_offset: float = 0.0,
    on_step=None,
) -> TtsArtifact:
    """合成分镜旁白的纯 I/O 段：合成（edge-tts）、探测（ffprobe）、补留白（ffmpeg）、
    上传（MinIO）。不碰数据库；产物由 apply_tts_artifact 写到分镜上。

    发声参数按「显式 > 风格预设 > 分镜上次配音 > 系统缺省」解析；音频缓存键包含全部
    发声参数：旁白、音色、语速或风格任一不同都是不同的音频。beats 是叙事留白节拍
    （PRD §5.7.4，来自内容模板声明）：lead/tail 以 ffmpeg 补进音频，词级时间戳整体
    平移 lead——动画的 word 锚点仍对得上真实语音。on_step(step) 在四个步骤边界被
    调用（合成 / 探测 / 补留白 / 上传），长任务用它维护明细里的当前步骤。
    """
    options = tts_service.resolve_speech(
        voice,
        style,
        rate,
        stored_voice=shot.voice,
        stored_style=shot.voice_style,
        stored_rate=shot.voice_rate,
    )
    if not shot.narration.strip():
        raise ValueError("旁白为空，无法配音")

    def report(step: str) -> None:
        if on_step is not None:
            on_step(step)

    tmp_dir = render_service.renders_root() / "tmp" / "tts"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    local = tmp_dir / f"{shot.id}.mp3"
    report("合成")
    speech = await tts_service.synthesize_speech(
        shot.narration,
        options.voice,
        local,
        rate=options.rate,
        volume=options.volume,
        pitch=options.pitch,
    )
    lead, tail = beats or (0.0, 0.0)
    report("探测")
    audio_duration = await tts_service.probe_duration(local)
    if lead > 0 or tail > 0:
        report("补留白")
        audio_duration = await tts_service.apply_silence(local, lead, tail, audio_duration)
    digest_source = (
        f"{shot.narration}|{options.voice}|{options.rate}|{options.volume}|{options.pitch}"
        f"|silence={lead:.2f},{tail:.2f}"
    )
    digest = hashlib.sha1(digest_source.encode()).hexdigest()[:12]
    key = f"tts/{shot.id}/{digest}.mp3"
    report("上传")
    try:
        await asyncio.to_thread(get_storage().put_file, key, local, "audio/mpeg")
    except Exception as error:  # noqa: BLE001 - MinIO SDK 与文件系统的异常类型不稳定
        # 存储失败也是配音的 I/O 失败，与其他环节同一出口（长任务按 tts_error 中止、
        # 同步路径 502），不走调度异常路径置 internal_error；取消不是 Exception，不受影响。
        raise tts_service.TTSError(
            f"配音文件上传失败：{error.__class__.__name__}: {error}"
        ) from error

    # 词级时间戳按前置留白平移：动画的 at:"word:…" 锚点仍指向真实语音时刻。
    shifted = [word.offset(word_offset) for word in speech.words]
    return TtsArtifact(
        key=key,
        audio_duration=round(audio_duration, 3),
        voice=options.voice,
        style=options.style,
        rate=options.rate,
        subtitles=tts_service.build_cues(shot.narration, audio_duration, words=shifted),
        narration_cues=[word.as_dict() for word in shifted],
        duration_needed=math.ceil(audio_duration + 0.6),
    )


def apply_tts_artifact(shot: Shot, artifact: TtsArtifact) -> None:
    """把配音产物写到分镜上（纯内存写，含按音频长度调整时长）。调用方负责提交。"""
    shot.audio_key = artifact.key
    shot.audio_duration = artifact.audio_duration
    shot.voice = artifact.voice
    shot.voice_style = artifact.style
    shot.voice_rate = artifact.rate
    shot.subtitles = artifact.subtitles
    shot.narration_cues = artifact.narration_cues
    if artifact.duration_needed > shot.duration:
        shot.duration = float(artifact.duration_needed)
    _sync_scene_duration(shot)


async def synthesize_shot(
    shot: Shot,
    *,
    voice: str | None = None,
    style: str | None = None,
    rate: int | None = None,
    beats: tuple[float, float] | None = None,
    word_offset: float = 0.0,
) -> Shot:
    """合成分镜旁白并写回：I/O 段（synthesize_shot_audio）+ 落库段（apply_tts_artifact）。

    同步配音路径（单镜配音与旧批量接口）用；长任务 runner 分开调用两段，保证取消
    不会打断写库。
    """
    artifact = await synthesize_shot_audio(
        shot, voice=voice, style=style, rate=rate, beats=beats, word_offset=word_offset
    )
    apply_tts_artifact(shot, artifact)
    return shot


async def render_shot_media(db, shot_id: str) -> Shot:
    """渲染（或从缓存取）场景里带 manim 的视频片段并回填 src。

    片段的 key 由参数决定：src 已经等于期望 key 的元素直接命中缓存，所以反复调用是安全的。
    场景没有任何变化时不写版本记录；渲染失败的元素保持原样，失败说明写进 dsl_errors 供工作台展示。
    """
    shot = await get_shot(db, shot_id)
    if not shot.scene:
        raise ValueError("该分镜还没有场景，请先生成分镜")
    scene, warnings = await manim_service.prepare_scene_media(shot.scene)
    shot.dsl_errors = warnings or None
    if scene != shot.scene:
        shot.scene = scene
        record_scene_version(db, shot, source="media")
    await db.commit()
    await db.refresh(shot)
    return shot


async def list_scene_versions(db, shot_id: str) -> list[SceneVersionOut]:
    """分镜的版本快照，最新在前。不带完整场景，历史面板只需要来源、时间与说明。"""
    await get_shot(db, shot_id)
    rows = (
        (
            await db.execute(
                select(SceneVersion)
                .where(SceneVersion.shot_id == shot_id)
                .order_by(SceneVersion.version.desc())
            )
        )
        .scalars()
        .all()
    )
    return [_version_out(row, with_scene=False) for row in rows]


async def get_scene_version(db, shot_id: str, version: int) -> SceneVersionOut:
    await get_shot(db, shot_id)
    return _version_out(await _load_version(db, shot_id, version), with_scene=True)


async def restore_scene_version(db, shot_id: str, version: int) -> Shot:
    """把分镜场景恢复到指定版本。

    恢复本身也记一条版本（source=restore，说明里写明来自哪个版本），所以恢复可以再被「恢复」回去。
    恢复的是场景与它的原始 layout；旁白、配音与字幕不属于场景版本，保持现状。
    """
    shot = await get_shot(db, shot_id)
    row = await _load_version(db, shot_id, version)
    validation = validate_scene(row.scene)
    if not validation.success:
        raise SceneValidationError(validation.issues)
    shot.scene = validation.scene
    shot.layout = copy.deepcopy(row.layout)
    shot.dsl_status = "ok"
    shot.dsl_errors = None
    record_scene_version(db, shot, source="restore", note=f"恢复到 v{version}")
    await db.commit()
    await db.refresh(shot)
    return shot


async def _load_version(db, shot_id: str, version: int) -> SceneVersion:
    row = (
        await db.execute(
            select(SceneVersion).where(
                SceneVersion.shot_id == shot_id, SceneVersion.version == version
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError("该版本不存在")
    return row


def _version_out(row: SceneVersion, *, with_scene: bool) -> SceneVersionOut:
    scene = row.scene or {}
    elements = scene.get("elements") or []
    return SceneVersionOut(
        version=row.version,
        source=row.source,
        source_label=VERSION_SOURCE_LABELS.get(row.source, row.source),
        note=row.note,
        created_at=row.created_at,
        element_count=len(elements) if isinstance(elements, list) else 0,
        layout=row.layout,
        scene=row.scene if with_scene else None,
    )


async def tts_shot(
    db, shot_id: str, voice: str | None, style: str | None = None, rate: int | None = None
) -> Shot:
    """只给这一个分镜配音（分镜独立配音，PRD §5.7.1）。

    与整片配音同一套叙事留白节拍（PRD §5.7.4）：按内容模板声明的 lead_in / outro
    与该镜的顺序决定首镜留白与末镜收束——单独配音不能悄悄丢掉节拍，否则同一镜
    「整片配音」与「单镜重配」的音频与字幕时间戳会不一致。
    """
    shot = await get_shot(db, shot_id)
    project = await get_project(db, shot.project_id, with_shots=True)
    beats = _project_beats(project)
    ordered = sorted(project.shots, key=lambda item: item.order_index)
    index = next((i for i, item in enumerate(ordered) if item.id == shot.id), 0)
    lead, tail = silence_for_shot(beats, index, len(ordered))
    await synthesize_shot(
        shot, voice=voice, style=style, rate=rate, beats=(lead, tail), word_offset=lead
    )
    await refresh_project_duration(db, shot.project_id)
    await db.commit()
    await db.refresh(shot)
    return shot


def shot_audio_cache_name(shot: Shot) -> str:
    """配音的本地缓存文件名：带 audio_key 哈希，换配音后是新文件，不会复用旧音频。"""
    digest = hashlib.sha1((shot.audio_key or "").encode()).hexdigest()[:12]
    return f"{shot.id}-{digest}.mp3"


async def read_shot_audio(shot: Shot, tmp_dir: Path) -> Path:
    """把配音放到本地（供渲染使用），返回本地路径。

    缓存按 audio_key 区分（对象 key 不可变，同一 key 的内容恒定）；本地文件与对象
    大小一致才复用，半途写入的残缺文件按对象重新落盘。只看「文件存在」会先静音导出、
    后配音再导出时装进静音文件（旧配音同理），不要退回去。
    """
    if not shot.audio_key:
        raise ValueError("该分镜还没有配音")
    target = tmp_dir / shot_audio_cache_name(shot)
    target.parent.mkdir(parents=True, exist_ok=True)
    expected_size = get_storage().stat(shot.audio_key).size
    if not target.exists() or target.stat().st_size != expected_size:
        target.write_bytes(get_storage().get_bytes(shot.audio_key))
    return target
