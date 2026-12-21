"""项目分享路由（PRD 第四阶段）：分享包的导出下载与导入。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.services import share as share_service

router = APIRouter(prefix="/api/projects", tags=["share"])


@router.get("/{project_id}/share")
async def export_share_package(project_id: str, db: AsyncSession = Depends(get_db)):
    """导出项目分享包（JSON）：分镜、生成好的场景与自定义模板一并带走，导入即可继续创作。"""
    package = await share_service.export_project_package(db, project_id)
    # HTTP 头只能 latin-1：中文项目名转成 ASCII 安全的文件名（RFC 5987 的扩展语法不必要）。
    raw_name = str(package["project"].get("name") or "project")
    safe_name = "".join(
        ch if ch.isascii() and (ch.isalnum() or ch in "-_") else "_" for ch in raw_name
    )
    safe_name = (safe_name.strip("_") or "project")[:40]
    return JSONResponse(
        content=package,
        headers={"Content-Disposition": f'attachment; filename="{safe_name}.share.json"'},
    )


@router.post("/import")
async def import_share_package(payload: dict, db: AsyncSession = Depends(get_db)):
    """导入项目分享包：新 id 重建项目与分镜；缺失素材清单随响应返回。"""
    try:
        result = await share_service.import_project_package(db, payload)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    project = result["project"]
    return {
        "project_id": project.id,
        "name": project.name,
        "missing_assets": result["missing_assets"],
        "hint": result["hint"],
    }
