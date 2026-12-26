"""素材库路由：项目素材的上传、列表、设为封面与删除。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import ensure_asset_project_idle, get_db
from app.schemas.api import AssetOut, ProjectOut
from app.services import assets as svc

router = APIRouter(prefix="/api", tags=["assets"])


@router.get("/projects/{project_id}/assets", response_model=list[AssetOut])
async def list_assets(project_id: str, db: AsyncSession = Depends(get_db)):
    return await svc.list_assets(db, project_id)


@router.post(
    "/projects/{project_id}/assets", response_model=AssetOut, status_code=status.HTTP_201_CREATED
)
async def upload_asset(project_id: str, file: UploadFile, db: AsyncSession = Depends(get_db)):
    """上传一个文件（multipart 字段名 file）。格式、大小与文件头不合规分别返回 400 / 413。"""
    return await svc.create_asset(db, project_id, file)


@router.post("/assets/{asset_id}/cover", response_model=ProjectOut)
async def set_cover(asset_id: str, db: AsyncSession = Depends(get_db)):
    return await svc.set_cover(db, asset_id)


@router.delete(
    "/assets/{asset_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(ensure_asset_project_idle)],
)
async def delete_asset(asset_id: str, db: AsyncSession = Depends(get_db)):
    """删除素材；仍被分镜场景引用时返回 409，并列出引用它的分镜。"""
    await svc.delete_asset(db, asset_id)
