"""项目分享服务（PRD 第四阶段）：从数据库组装分享包 / 把分享包写回成新项目。

导出：项目元数据 + 全部分镜（含生成好的场景）+ 素材引用清单 + 自定义模板定义。
导入：新 id 重建项目与分镜（场景直接可用），素材按对象 key 匹配——同一实例直接命中
对象存储；缺失的素材列进缺失清单返回（跨实例分享时用户需要重新上传）。自定义模板
在导入时重建（新 id，template_key 重映射）。
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.share import build_package, validate_package
from app.models import Asset, ContentTemplate, Project, Shot
from app.services.projects import NotFoundError

# 导入时跳过的分镜字段：场景里的媒体引用按原 key 保留（同一实例直接命中）。
_MISSING_ASSET_HINT = "跨实例导入时素材对象不在存储里，需要重新上传并替换场景引用"


async def export_project_package(db: AsyncSession, project_id: str) -> dict:
    """项目 → 分享包（dict，由路由序列化下载）。"""
    project = await _get_project_or_raise(db, project_id)
    shots = sorted(project.shots, key=lambda item: item.order_index)
    shot_dicts = [
        {
            "order_index": shot.order_index,
            "title": shot.title,
            "narration": shot.narration,
            "visual": shot.visual,
            "key_message": shot.key_message,
            "transition": shot.transition,
            "duration": shot.duration,
            "components": shot.components,
            "scene": shot.scene,
            "layout": shot.layout,
            "subtitles": shot.subtitles,
            "narration_cues": shot.narration_cues,
            "voice_style": shot.voice_style,
            "voice_rate": shot.voice_rate,
        }
        for shot in shots
    ]
    assets = [
        {
            "key": asset.key,
            "kind": asset.kind,
            "filename": asset.name,
            "aspect_ratio": asset.aspect_ratio,
            "content_type": asset.content_type,
            "size": asset.size,
            "width": asset.width,
            "height": asset.height,
            "duration": asset.duration,
        }
        for asset in (await db.scalars(select(Asset).where(Asset.project_id == project.id))).all()
    ]
    template = None
    if project.template_key and project.template_key.startswith("custom:"):
        row = await db.scalar(
            select(ContentTemplate).where(
                ContentTemplate.id == project.template_key.removeprefix("custom:")
            )
        )
        if row is not None:
            template = {
                "label": row.name,
                "structure": row.structure,
                "hook": row.hook,
                "hint": row.hint,
            }
    return build_package(
        project={
            "name": project.name,
            "topic": project.topic,
            "audience": project.audience,
            "description": project.description,
            "plan": project.plan,
            "brief": project.brief,
            "origins": project.origins,
            "style_preset": project.style_preset,
            "subtitle_style": project.subtitle_style,
            "source_kind": project.source_kind,
            "source_content": project.source_content,
            "publish_copy": project.publish_copy,
            "template_key": project.template_key,
            "narrative_pattern": project.narrative_pattern,
        },
        shots=shot_dicts,
        assets=assets,
        template=template,
    )


async def import_project_package(db: AsyncSession, package: dict) -> dict:
    """分享包 → 新项目。返回 {"project", "missing_assets"}；包不合法抛 ValueError。"""
    validate_package(package)
    meta = package["project"]

    template_key = meta.get("template_key")
    if template_key and template_key.startswith("custom:"):
        template_key = await _rebuild_custom_template(db, package.get("template"))

    project = Project(
        name=str(meta.get("name") or meta.get("topic") or "导入的项目")[:120],
        topic=str(meta.get("topic") or ""),
        audience=meta.get("audience"),
        description=meta.get("description"),
        status="storyboarded" if package.get("shots") else "draft",
        plan=meta.get("plan"),
        llm_provider="imported",
        style_preset=meta.get("style_preset"),
        source_kind=meta.get("source_kind"),
        source_content=meta.get("source_content"),
        subtitle_style=meta.get("subtitle_style"),
        music=None,
        template_key=template_key,
        narrative_pattern=meta.get("narrative_pattern"),
        publish_copy=meta.get("publish_copy"),
    )
    # 创作要求与来源一起写（origins 存在 brief JSON 里，Project.origins 是只读属性）。
    from app.services.projects import _write_brief

    brief = meta.get("brief") or {
        "topic": meta.get("topic") or "",
        "audience": meta.get("audience") or "",
    }
    _write_brief(project, brief, meta.get("origins"))
    db.add(project)
    await db.flush()

    known_asset_keys = set((await db.scalars(select(Asset.key))).all())
    missing_assets: list[dict] = []
    for item in package.get("assets") or []:
        if item.get("key") not in known_asset_keys:
            missing_assets.append(item)

    for index, shot_data in enumerate(package.get("shots") or []):
        shot = Shot(
            project_id=project.id,
            order_index=shot_data.get("order_index", index),
            title=str(shot_data.get("title") or "未命名分镜")[:60],
            narration=shot_data.get("narration") or "",
            visual=shot_data.get("visual") or "",
            key_message=shot_data.get("key_message"),
            transition=shot_data.get("transition") or "none",
            duration=float(shot_data.get("duration") or 0),
            components=shot_data.get("components"),
            scene=shot_data.get("scene"),
            layout=shot_data.get("layout"),
            subtitles=shot_data.get("subtitles"),
            narration_cues=shot_data.get("narration_cues"),
            voice_style=shot_data.get("voice_style"),
            voice_rate=shot_data.get("voice_rate"),
            dsl_status="ok" if shot_data.get("scene") else "none",
        )
        db.add(shot)

    from app.services.projects import refresh_project_duration

    await db.flush()
    await refresh_project_duration(db, project.id)
    await db.commit()
    await db.refresh(project)
    return {"project": project, "missing_assets": missing_assets, "hint": _MISSING_ASSET_HINT}


async def _rebuild_custom_template(db: AsyncSession, template: dict | None) -> str | None:
    if not isinstance(template, dict):
        return None
    row = ContentTemplate(
        id=str(uuid.uuid4()),
        name=str(template.get("label") or "导入的模板")[:60],
        structure=template.get("structure") or [],
        hook=template.get("hook"),
        hint=template.get("hint"),
    )
    db.add(row)
    await db.flush()
    return f"custom:{row.id}"


async def _get_project_or_raise(db: AsyncSession, project_id: str) -> Project:
    project = await db.scalar(select(Project).where(Project.id == project_id).options())
    if project is None:
        raise NotFoundError(f"项目不存在：{project_id}")
    await db.refresh(project, ["shots"])
    return project
