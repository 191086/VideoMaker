import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import health_router
from app.api.ai_jobs import router as ai_jobs_router
from app.api.assets import router as assets_router
from app.api.components import router as components_router
from app.api.manim import router as manim_router
from app.api.media import router as media_router
from app.api.metrics import router as metrics_router
from app.api.papers import router as papers_router
from app.api.projects import router as projects_router
from app.api.render_jobs import router as render_jobs_router
from app.api.share import router as share_router
from app.api.shots import router as shots_router
from app.api.templates import router as templates_router
from app.core.config import get_settings
from app.services.ai_jobs import JobConflictError, scan_at_startup, shutdown_jobs
from app.services.assets import AssetInUseError, AssetTooLargeError
from app.services.llm import LLMError
from app.services.manim import ManimError
from app.services.projects import NotFoundError, ReviewBlockedError, SceneValidationError
from app.services.render import RenderError
from app.services.storage import get_storage
from app.services.tts import TTSError

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    try:
        await asyncio.to_thread(get_storage().ensure_bucket)
    except Exception as error:  # noqa: BLE001 - 存储不可用不应阻止 API 启动，健康检查会暴露问题
        logger.warning("MinIO 暂不可用，跳过 bucket 初始化：%s", error)
    # 启动扫描：上个进程残留的进行中任务置终态（已请求取消的置 cancelled）。
    await scan_at_startup()
    yield
    # 关闭时尽力置终态；置不上的由下次启动扫描兜底。
    await shutdown_jobs()


def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Content-Disposition"],
    )

    application.include_router(health_router, prefix="/api")
    application.include_router(ai_jobs_router)
    application.include_router(projects_router)
    application.include_router(shots_router)
    application.include_router(render_jobs_router)
    application.include_router(media_router)
    application.include_router(manim_router)
    application.include_router(assets_router)
    application.include_router(templates_router)
    application.include_router(papers_router)
    application.include_router(components_router)
    application.include_router(share_router)
    application.include_router(metrics_router)

    @application.exception_handler(NotFoundError)
    async def _not_found(_: Request, exc: NotFoundError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    # 其余素材不合规（格式、内容与扩展名不符）是 AssetValidationError → ValueError → 400。
    @application.exception_handler(AssetTooLargeError)
    async def _asset_too_large(_: Request, exc: AssetTooLargeError) -> JSONResponse:
        return JSONResponse(status_code=413, content={"detail": str(exc)})

    @application.exception_handler(AssetInUseError)
    async def _asset_in_use(_: Request, exc: AssetInUseError) -> JSONResponse:
        return JSONResponse(
            status_code=409,
            content={"detail": {"message": exc.message, "shots": exc.usages}},
        )

    @application.exception_handler(ReviewBlockedError)
    async def _review_blocked(_: Request, exc: ReviewBlockedError) -> JSONResponse:
        return JSONResponse(
            status_code=409,
            content={
                "detail": {
                    "message": str(exc),
                    "issues": [i.as_dict() for i in exc.issues],
                }
            },
        )

    # AI 任务冲突：重复发起 job_already_running / 任务进行中写受保护路由 project_job_running。
    @application.exception_handler(JobConflictError)
    async def _job_conflict(_: Request, exc: JobConflictError) -> JSONResponse:
        return JSONResponse(
            status_code=409,
            content={
                "detail": {
                    "code": exc.code,
                    "job_id": exc.job.id if exc.job is not None else None,
                    "kind": exc.job.kind if exc.job is not None else None,
                    "message": exc.message,
                }
            },
        )

    @application.exception_handler(SceneValidationError)
    async def _scene_invalid(_: Request, exc: SceneValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={
                "detail": {
                    "message": "Scene DSL 校验失败",
                    "issues": [i.as_dict() for i in exc.issues],
                }
            },
        )

    @application.exception_handler(ValueError)
    async def _bad_request(_: Request, exc: ValueError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    @application.exception_handler(LLMError)
    async def _llm_error(_: Request, exc: LLMError) -> JSONResponse:
        return JSONResponse(status_code=502, content={"detail": f"LLM 调用失败：{exc}"})

    @application.exception_handler(ManimError)
    async def _manim_error(_: Request, exc: ManimError) -> JSONResponse:
        return JSONResponse(status_code=502, content={"detail": f"Manim 片段渲染失败：{exc}"})

    @application.exception_handler(TTSError)
    async def _tts_error(_: Request, exc: TTSError) -> JSONResponse:
        return JSONResponse(status_code=502, content={"detail": f"配音失败：{exc}"})

    @application.exception_handler(RenderError)
    async def _render_error(_: Request, exc: RenderError) -> JSONResponse:
        return JSONResponse(status_code=502, content={"detail": f"渲染失败：{exc}"})

    return application


app = create_app()
