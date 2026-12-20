"""内容模板路由（PRD §6）：内置七种 + 用户另存的自定义模板。"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.schemas.api import SaveTemplateRequest, TemplateCreate, TemplateOut
from app.services import projects as svc

router = APIRouter(prefix="/api/templates", tags=["templates"])


@router.get("")
async def list_templates(db: AsyncSession = Depends(get_db)) -> dict:
    return await svc.list_templates(db)


@router.post("", response_model=TemplateOut, status_code=status.HTTP_201_CREATED)
async def create_template(
    payload: TemplateCreate, db: AsyncSession = Depends(get_db)
) -> TemplateOut:
    """把修改过的结构另存为自定义模板。"""
    from app.models import ContentTemplate

    template = ContentTemplate(
        id=str(uuid.uuid4()),
        name=payload.name.strip()[:60] or "自定义模板",
        structure=payload.structure,
        hook=payload.hook,
        hint=payload.hint,
    )
    db.add(template)
    await db.commit()
    await db.refresh(template)
    return TemplateOut(
        key=f"custom:{template.id}",
        label=template.name,
        structure=template.structure,
        hook=template.hook,
        hint=template.hint,
        custom=True,
        created_at=template.created_at,
    )


@router.delete("/{template_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_template(template_id: str, db: AsyncSession = Depends(get_db)) -> None:
    try:
        await svc.delete_template(db, template_id)
    except svc.NotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post(
    "/from-project/{project_id}", response_model=TemplateOut, status_code=status.HTTP_201_CREATED
)
async def save_template_from_project(
    project_id: str, payload: SaveTemplateRequest, db: AsyncSession = Depends(get_db)
) -> TemplateOut:
    """把修改后的项目策划结构另存为自定义模板（PRD §6）。"""

    template = await svc.save_project_template(db, project_id, payload.name)
    return TemplateOut(
        key=f"custom:{template.id}",
        label=template.name,
        structure=template.structure,
        hook=template.hook,
        hint=template.hint,
        custom=True,
        created_at=template.created_at,
    )
