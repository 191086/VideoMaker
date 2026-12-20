"""质量指标（PRD §12）的聚合：埋点种类白名单 + collect 的指标计算（内存库）。"""

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import MetricEvent, Project, Shot
from app.services.metrics import KINDS, collect, record


async def test_record_rejects_unknown_kinds(db: AsyncSession) -> None:
    with pytest.raises(ValueError):
        await record(db, project_id="p", kind="not_a_kind")


async def test_collect_computes_the_prd_metrics(db: AsyncSession) -> None:
    """创作完成率 / DSL 一次通过率 / 重新生成率 / 布局复用率按事件与现有表计算。"""
    project = Project(name="指标项目", topic="梯度下降", status="exported")
    db.add(project)
    await db.flush()
    for index in range(3):
        db.add(
            Shot(
                project_id=project.id, order_index=index, title=f"镜{index}", scene={"elements": []}
            )
        )
    # 镜 1 / 镜 2 带原始 layout（组合优先）；镜 0 只有场景。
    db.add(
        Shot(
            project_id=project.id,
            order_index=3,
            title="镜3",
            scene={"elements": []},
            layout={"archetype": "pipeline"},
        )
    )
    db.add(
        Shot(
            project_id=project.id,
            order_index=4,
            title="镜4",
            scene={"elements": []},
            layout={"archetype": "hero_statement"},
        )
    )
    await db.flush()

    await record(db, project_id=project.id, kind="plan_generated")
    for attempts in (1, 1, 2):
        await record(db, project_id=project.id, kind="scene_generated", value=attempts)
    await record(db, project_id=project.id, kind="export_succeeded", value=58.4)
    await db.commit()

    metrics = await collect(db)
    assert metrics["projects"]["total"] >= 1 and metrics["projects"]["exported"] >= 1
    assert metrics["completionRate"] is not None and metrics["completionRate"] <= 1
    # 3 次场景生成里 2 次一次通过。
    assert metrics["dslFirstPassRate"] == round(2 / 3, 3)
    assert metrics["sceneAttemptsAvg"] == round((1 + 1 + 2) / 3, 2)
    assert metrics["events"]["planGenerated"] >= 1
    assert metrics["events"]["scenesGenerated"] >= 3
    assert metrics["events"]["exportsSucceeded"] >= 1
    # 布局复用率：本项目的 5 个分镜里 2 个带原始 layout。
    assert metrics["layoutReuseRate"] is not None and 0 < metrics["layoutReuseRate"] < 1
    # KINDS 覆盖所有聚合引用的种类。
    assert set(KINDS) >= {"plan_generated", "scene_generated", "export_succeeded"}
    events = (await db.execute(select(MetricEvent))).scalars().all()
    assert len(events) >= 5
