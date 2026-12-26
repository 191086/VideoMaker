from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import ensure_project_idle, get_db
from app.schemas.api import (
    BriefExtractRequest,
    BriefOut,
    CoverRequest,
    PlanRequest,
    ProjectCreate,
    ProjectDetail,
    ProjectOut,
    ProjectUpdate,
    RenderJobOut,
    ReviewResult,
    SaveTemplateRequest,
    ShotCreate,
    ShotOut,
    ShotsMergeRequest,
    StoryboardRequest,
    TemplateOut,
    TTSRequest,
)
from app.services import projects as svc

router = APIRouter(prefix="/api/projects", tags=["projects"])


@router.post("", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
async def create_project(payload: ProjectCreate, db: AsyncSession = Depends(get_db)):
    return await svc.create_project(db, payload)


@router.get("", response_model=list[ProjectOut])
async def list_projects(db: AsyncSession = Depends(get_db)):
    return await svc.list_projects(db)


@router.post("/extract-brief", response_model=BriefOut)
async def extract_brief(payload: BriefExtractRequest, db: AsyncSession = Depends(get_db)):
    """从用户输入里提取创作要求：显式给出的字段原样保留，其余由 AI 推断。不落库。"""
    return await svc.extract_brief(payload)


@router.get("/{project_id}", response_model=ProjectDetail)
async def get_project(project_id: str, db: AsyncSession = Depends(get_db)):
    return await svc.get_project(db, project_id, with_shots=True)


@router.post(
    "/{project_id}/import-script",
    response_model=ProjectDetail,
    dependencies=[Depends(ensure_project_idle)],
)
async def import_script(project_id: str, db: AsyncSession = Depends(get_db)):
    """把项目创建时带的视频脚本整理成分镜（替换现有分镜）。"""
    return await svc.import_script(db, project_id)


@router.patch("/{project_id}", response_model=ProjectOut)
async def update_project(
    project_id: str, payload: ProjectUpdate, db: AsyncSession = Depends(get_db)
):
    return await svc.update_project(db, project_id, payload)


@router.post(
    "/{project_id}/save-template", response_model=TemplateOut, status_code=status.HTTP_201_CREATED
)
async def save_template(
    project_id: str, payload: SaveTemplateRequest, db: AsyncSession = Depends(get_db)
):
    """把修改后的项目策划结构另存为自定义内容模板（PRD §6）。"""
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


@router.post(
    "/{project_id}/apply-style",
    response_model=ProjectDetail,
    dependencies=[Depends(ensure_project_idle)],
)
async def apply_style(project_id: str, db: AsyncSession = Depends(get_db)):
    return await svc.apply_style_preset(db, project_id)


@router.post(
    "/{project_id}/duplicate", response_model=ProjectDetail, status_code=status.HTTP_201_CREATED
)
async def duplicate_project(project_id: str, db: AsyncSession = Depends(get_db)):
    """复制项目：分镜、场景、配音引用与版本历史一并带上，原项目不受影响。"""
    return await svc.duplicate_project(db, project_id)


@router.delete(
    "/{project_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(ensure_project_idle)],
)
async def delete_project(project_id: str, db: AsyncSession = Depends(get_db)):
    await svc.delete_project(db, project_id)


@router.post("/{project_id}/plan", response_model=ProjectOut)
async def generate_plan(
    project_id: str, payload: PlanRequest | None = None, db: AsyncSession = Depends(get_db)
):
    """生成策划；payload.section 指定只重新生成哪一部分，其余部分保持不变。"""
    request = payload or PlanRequest()
    return await svc.generate_plan(
        db, project_id, section=request.section, target_duration=request.target_duration
    )


@router.post(
    "/{project_id}/script",
    response_model=ProjectDetail,
    dependencies=[Depends(ensure_project_idle)],
)
async def generate_script(project_id: str, db: AsyncSession = Depends(get_db)):
    return await svc.generate_script(db, project_id)


@router.post("/{project_id}/review", response_model=ReviewResult)
async def review_project(project_id: str, db: AsyncSession = Depends(get_db)):
    """技术内容审核（PRD §5.2.5）：分级列出脚本里的技术问题；生成分镜前自动执行。"""
    return await svc.review_project(db, project_id)


@router.post(
    "/{project_id}/storyboard",
    response_model=ProjectDetail,
    dependencies=[Depends(ensure_project_idle)],
)
async def generate_storyboard(
    project_id: str,
    payload: StoryboardRequest | None = None,
    db: AsyncSession = Depends(get_db),
):
    regenerate = bool(payload and payload.regenerate)
    confirm = bool(payload and payload.confirmReviewErrors)
    return await svc.generate_storyboard(
        db, project_id, regenerate=regenerate, confirm_review_errors=confirm
    )


@router.post(
    "/{project_id}/tts",
    response_model=ProjectDetail,
    dependencies=[Depends(ensure_project_idle)],
)
async def generate_tts(
    project_id: str, payload: TTSRequest | None = None, db: AsyncSession = Depends(get_db)
):
    voice = payload.voice if payload else None
    style = payload.style if payload else None
    rate = payload.rate if payload else None
    return await svc.generate_tts(db, project_id, voice, style=style, rate=rate)


@router.post("/{project_id}/cover", response_model=ProjectOut)
async def set_cover(
    project_id: str,
    payload: CoverRequest,
    db: AsyncSession = Depends(get_db),
):
    """从最后一次成片的任意一帧做封面，可叠加标题（PRD §5.8.5）。"""
    return await svc.set_project_cover(db, project_id, at=payload.time, title=payload.title)


@router.post("/{project_id}/publish-copy", response_model=ProjectOut)
async def generate_publish_copy(project_id: str, db: AsyncSession = Depends(get_db)):
    """AI 生成发布文案（标题 / 正文 / 话题标签），存到项目上供编辑与一键复制。"""
    return await svc.generate_publish_copy(db, project_id)


@router.get("/{project_id}/publish-spec")
async def publish_spec(project_id: str, platform: str = "auto", db: AsyncSession = Depends(get_db)):
    """发布规格检查（PRD §5.8.5）：按目标平台校验成片的时长 / 分辨率 / 码率。"""
    return await svc.publish_spec(db, project_id, platform)


@router.get("/{project_id}/export-checks")
async def export_checks(project_id: str, db: AsyncSession = Depends(get_db)):
    """导出前检查（PRD §5.8.4）：静态问题逐镜列出，error 建议先修、warning 自行取舍。"""
    issues = await svc.run_export_checks(db, project_id)
    return {"issues": issues, "errors": sum(1 for issue in issues if issue["level"] == "error")}


@router.post(
    "/{project_id}/export",
    response_model=RenderJobOut,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(ensure_project_idle)],
)
async def export_project(project_id: str, db: AsyncSession = Depends(get_db)):
    return await svc.create_export_job(db, project_id)


@router.post(
    "/{project_id}/shots",
    response_model=ShotOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(ensure_project_idle)],
)
async def add_shot(project_id: str, payload: ShotCreate, db: AsyncSession = Depends(get_db)):
    return await svc.add_shot(db, project_id, payload)


@router.post(
    "/{project_id}/shots/merge",
    response_model=ProjectDetail,
    dependencies=[Depends(ensure_project_idle)],
)
async def merge_shots(
    project_id: str, payload: ShotsMergeRequest, db: AsyncSession = Depends(get_db)
):
    """合并相邻的几个镜头：第一个镜头保留，其余并入。"""
    return await svc.merge_shots(db, project_id, payload.shot_ids)


@router.post(
    "/{project_id}/shots/reorder",
    response_model=ProjectDetail,
    dependencies=[Depends(ensure_project_idle)],
)
async def reorder_shots(project_id: str, payload: dict, db: AsyncSession = Depends(get_db)):
    order = payload.get("order")
    if not isinstance(order, list) or not all(isinstance(item, str) for item in order):
        raise ValueError("order 必须是分镜 id 数组")
    return await svc.reorder_shots(db, project_id, order)
