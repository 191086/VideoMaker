from collections.abc import AsyncIterator

from fastapi import Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import SessionLocal
from app.models import Asset, Shot
from app.services.ai_jobs import JobConflictError, find_active_job
from app.services.projects import NotFoundError


async def get_db() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session


async def ensure_project_idle(project_id: str, db: AsyncSession = Depends(get_db)) -> None:
    """项目有进行中 AI 任务时，写该项目分镜数据的路由返回 409 project_job_running
    （守卫矩阵见设计文档 §5.2，与 kind 无关；导出任务不在此列，照旧放行）。"""
    job = await find_active_job(db, project_id)
    if job is not None:
        raise JobConflictError(
            code="project_job_running",
            job=job,
            message="任务进行中，暂不能修改分镜",
        )


async def ensure_shot_project_idle(shot_id: str, db: AsyncSession = Depends(get_db)) -> None:
    """分镜级守卫：解析出分镜所属项目后走项目级检查。"""
    shot = (await db.execute(select(Shot.id, Shot.project_id).where(Shot.id == shot_id))).first()
    if shot is None:
        raise NotFoundError("分镜不存在")
    await ensure_project_idle(shot.project_id, db)


async def ensure_asset_project_idle(asset_id: str, db: AsyncSession = Depends(get_db)) -> None:
    """素材级守卫：删除素材写的是项目资产，任务进行中时同样禁止。"""
    asset = await db.get(Asset, asset_id)
    if asset is None:
        raise NotFoundError("素材不存在")
    await ensure_project_idle(asset.project_id, db)
