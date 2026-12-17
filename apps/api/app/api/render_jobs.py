from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.schemas.api import ComponentMeta, RenderJobOut
from app.services import projects as svc
from app.services.storage import get_storage

router = APIRouter(prefix="/api", tags=["render"])


@router.get("/meta/components", response_model=ComponentMeta)
async def component_meta():
    return ComponentMeta()


@router.get("/render-jobs/{job_id}", response_model=RenderJobOut)
async def get_render_job(job_id: str, db: AsyncSession = Depends(get_db)):
    return await svc.get_render_job(db, job_id)


@router.get("/render-jobs/{job_id}/download")
async def download_render(job_id: str, db: AsyncSession = Depends(get_db)):
    job = await svc.get_render_job(db, job_id)
    if job.status != "succeeded" or not job.output_key:
        raise ValueError("渲染尚未完成")
    storage = get_storage()
    stat = storage.stat(job.output_key)
    filename = f"algorithm-studio-{job.project_id[:8]}.mp4"
    return StreamingResponse(
        storage.open_stream(job.output_key),
        media_type="video/mp4",
        headers={
            "Content-Length": str(stat.size),
            "Content-Disposition": f'attachment; filename="{filename}"',
        },
    )
