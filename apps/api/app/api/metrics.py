"""质量指标路由（PRD §12）：埋点聚合出的创作完成率等指标，只读。"""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.services import metrics as metrics_service

router = APIRouter(prefix="/api", tags=["metrics"])


@router.get("/metrics")
async def quality_metrics(db: AsyncSession = Depends(get_db)):
    return await metrics_service.collect(db)
