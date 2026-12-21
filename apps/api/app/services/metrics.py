"""质量指标（PRD §12）：关键流程埋点与指标聚合。

埋点只在业务成功落库之后记录（失败不记，避免把「没发生」当数据）；聚合把事件与
现有表（项目状态、分镜版本）算成 PRD 关注的指标：创作完成率、DSL 一次通过率、
重新生成率、AI 修改成功率、布局原型复用率等。指标是运营数据，接口只读。
"""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import MetricEvent, Project, SceneVersion, Shot

# 埋点种类（record 之外的字符串会被忽略）。
KINDS = (
    "plan_generated",
    "script_generated",
    "storyboard_generated",
    "scene_generated",
    "tts_generated",
    "export_succeeded",
    "ai_edit_succeeded",
)


async def record(
    db: AsyncSession,
    *,
    project_id: str,
    kind: str,
    shot_id: str | None = None,
    value: float | None = None,
) -> None:
    """记录一条埋点。kind 必须在 KINDS 里（防手滑写出无法聚合的种类）。"""
    if kind not in KINDS:
        raise ValueError(f"未知的埋点种类：{kind}，可用：{', '.join(KINDS)}")
    db.add(
        MetricEvent(
            id=str(uuid.uuid4()),
            project_id=project_id,
            shot_id=shot_id,
            kind=kind,
            value=value,
        )
    )


async def collect(db: AsyncSession) -> dict:
    """把埋点与现有表算成 PRD §12 关注的质量指标。"""
    projects_total = (await db.execute(select(func.count()).select_from(Project))).scalar_one()
    projects_exported = (
        await db.execute(
            select(func.count()).select_from(Project).where(Project.status == "exported")
        )
    ).scalar_one()
    shots_total = (await db.execute(select(func.count()).select_from(Shot))).scalar_one()

    async def count(kind: str) -> int:
        return (
            await db.execute(
                select(func.count()).select_from(MetricEvent).where(MetricEvent.kind == kind)
            )
        ).scalar_one()

    async def avg_value(kind: str) -> float | None:
        return (
            await db.execute(select(func.avg(MetricEvent.value)).where(MetricEvent.kind == kind))
        ).scalar_one()

    # DSL 一次通过率：scene_generated 埋点的 value 是该次生成的尝试次数（含修复重试）。
    scene_avg = await avg_value("scene_generated")
    scene_events = (
        (await db.execute(select(MetricEvent.value).where(MetricEvent.kind == "scene_generated")))
        .scalars()
        .all()
    )
    first_pass = sum(1 for value in scene_events if value is not None and value == 1)

    # 重新生成率：生成过场景的分镜里，AI 版本多于一个的比例（版本历史按 shot 聚合）。
    shots_with_scene = (
        await db.execute(select(func.count()).select_from(Shot).where(Shot.scene.isnot(None)))
    ).scalar_one()
    regenerated = (
        await db.execute(
            select(func.count()).select_from(
                select(Shot.id, func.count(SceneVersion.id).label("versions"))
                .join(SceneVersion, SceneVersion.shot_id == Shot.id)
                .group_by(Shot.id)
                .having(func.count(SceneVersion.id) > 1)
                .subquery()
            )
        )
    ).scalar_one()

    # 布局原型复用率：生成好的场景里带原始 layout（组合优先）的比例。
    shots_with_layout = (
        await db.execute(select(func.count()).select_from(Shot).where(Shot.layout.isnot(None)))
    ).scalar_one()

    return {
        "projects": {"total": projects_total, "exported": projects_exported},
        "completionRate": round(projects_exported / projects_total, 3) if projects_total else None,
        "shots": {"total": shots_total, "withScene": shots_with_scene},
        "dslFirstPassRate": round(first_pass / len(scene_events), 3) if scene_events else None,
        "sceneAttemptsAvg": round(scene_avg, 2) if scene_avg is not None else None,
        "regenerationRate": round(regenerated / shots_with_scene, 3) if shots_with_scene else None,
        "layoutReuseRate": round(shots_with_layout / shots_with_scene, 3)
        if shots_with_scene
        else None,
        "events": {
            "planGenerated": await count("plan_generated"),
            "scriptGenerated": await count("script_generated"),
            "storyboardGenerated": await count("storyboard_generated"),
            "scenesGenerated": await count("scene_generated"),
            "ttsGenerated": await count("tts_generated"),
            "exportsSucceeded": await count("export_succeeded"),
            "aiEditSucceeded": await count("ai_edit_succeeded"),
        },
    }
