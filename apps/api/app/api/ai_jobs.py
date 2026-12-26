"""长任务接口（走查 #3）：发起、轮询、恢复与取消。契约与 render-jobs 同构。"""

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.schemas.api import AiJobCreate, AiJobOut
from app.services import ai_jobs as svc

router = APIRouter(prefix="/api", tags=["ai-jobs"])


@router.post(
    "/projects/{project_id}/ai-jobs",
    response_model=AiJobOut,
    status_code=status.HTTP_202_ACCEPTED,
)
async def create_ai_job(project_id: str, payload: AiJobCreate, db: AsyncSession = Depends(get_db)):
    """发起 AI 任务：立即返回 202，前端每 2 秒轮询。同一项目同时只允许一个任务
    （不分 kind），已有进行中任务返回 409 job_already_running。"""
    job = await svc.start_ai_job(db, project_id, payload)
    return svc.ai_job_out(job)


@router.get("/ai-jobs/{job_id}", response_model=AiJobOut)
async def get_ai_job(job_id: str, db: AsyncSession = Depends(get_db)):
    """轮询任务进度。"""
    job = await svc.get_ai_job(db, job_id)
    return svc.ai_job_out(job)


@router.get(
    "/projects/{project_id}/ai-jobs/latest",
    response_model=AiJobOut,
    responses={status.HTTP_204_NO_CONTENT: {"description": "该项目还没有 AI 任务"}},
)
async def latest_ai_job(project_id: str, db: AsyncSession = Depends(get_db)):
    """最近一条任务（进入页面恢复进度）；没有则 204。"""
    job = await svc.get_latest_job(db, project_id)
    if job is None:
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    return svc.ai_job_out(job)


@router.post("/ai-jobs/{job_id}/cancel", response_model=AiJobOut)
async def cancel_ai_job(job_id: str, db: AsyncSession = Depends(get_db)):
    """取消任务（幂等）：已结束的任务原样返回不报错。立刻中断在途的 LLM 调用，
    已完成的镜头保留，再点生成只补剩余。"""
    job = await svc.cancel_job(db, job_id)
    return svc.ai_job_out(job)
