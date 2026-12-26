from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import ensure_shot_project_idle, get_db
from app.schemas.api import (
    AIEditRequest,
    ProjectDetail,
    RefineOut,
    RefineRequest,
    RefineRoundOut,
    SceneVersionOut,
    ShotOut,
    ShotSplitRequest,
    ShotUpdate,
    TTSRequest,
)
from app.services import projects as svc
from app.services import render as render_service
from app.services.storage import get_storage

router = APIRouter(prefix="/api/shots", tags=["shots"])


@router.patch(
    "/{shot_id}",
    response_model=ShotOut,
    dependencies=[Depends(ensure_shot_project_idle)],
)
async def update_shot(shot_id: str, payload: ShotUpdate, db: AsyncSession = Depends(get_db)):
    return await svc.update_shot(db, shot_id, payload)


@router.delete(
    "/{shot_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(ensure_shot_project_idle)],
)
async def delete_shot(shot_id: str, db: AsyncSession = Depends(get_db)):
    await svc.delete_shot(db, shot_id)


@router.post(
    "/{shot_id}/duplicate",
    response_model=ProjectDetail,
    dependencies=[Depends(ensure_shot_project_idle)],
)
async def duplicate_shot(shot_id: str, db: AsyncSession = Depends(get_db)):
    """复制镜头：副本紧跟在原镜头后面。返回整个项目，分镜顺序以它为准。"""
    return await svc.duplicate_shot(db, shot_id)


@router.post(
    "/{shot_id}/split",
    response_model=ProjectDetail,
    dependencies=[Depends(ensure_shot_project_idle)],
)
async def split_shot(shot_id: str, payload: ShotSplitRequest, db: AsyncSession = Depends(get_db)):
    """把镜头按旁白拆成几个：第一段留在原镜头上，其余紧跟其后。"""
    return await svc.split_shot(db, shot_id, payload.parts)


@router.post(
    "/{shot_id}/regenerate",
    response_model=ShotOut,
    dependencies=[Depends(ensure_shot_project_idle)],
)
async def regenerate_shot(shot_id: str, db: AsyncSession = Depends(get_db)):
    """只重新生成这一个镜头的场景，其他镜头不受影响。

    生成失败返回 422 与校验问题，上一版场景原样保留。
    """
    return await svc.regenerate_shot(db, shot_id)


@router.post(
    "/{shot_id}/ai-edit",
    response_model=ShotOut,
    dependencies=[Depends(ensure_shot_project_idle)],
)
async def ai_edit_scene(shot_id: str, payload: AIEditRequest, db: AsyncSession = Depends(get_db)):
    shot, issues = await svc.ai_edit_scene(db, shot_id, payload.instruction)
    if issues:
        from app.services.projects import SceneValidationError

        raise SceneValidationError(issues)
    return shot


@router.post(
    "/{shot_id}/ai-refine",
    response_model=RefineOut,
    dependencies=[Depends(ensure_shot_project_idle)],
)
async def ai_refine_shot(
    shot_id: str, payload: RefineRequest | None = None, db: AsyncSession = Depends(get_db)
):
    """视觉自检回路：渲染静帧 → 评审 → 修改 → 复评。

    同步执行；真实模型下单次评审或修改约 1.5~2 分钟，含重试时整次请求可达十几分钟。
    """
    shot, result = await svc.ai_refine_shot(
        db, shot_id, max_rounds=payload.max_rounds if payload else None
    )
    return RefineOut(
        shot=shot,
        changed=result.changed,
        initial_score=result.initial_score,
        final_score=result.final_score,
        verdict=result.verdict,
        rounds=[
            RefineRoundOut(
                index=item.index,
                score_before=item.score_before,
                issues=item.issues,
                applied=item.applied,
                note=item.note,
            )
            for item in result.rounds
        ],
        remaining_issues=result.remaining_issues,
    )


@router.get("/{shot_id}/versions", response_model=list[SceneVersionOut])
async def list_scene_versions(shot_id: str, db: AsyncSession = Depends(get_db)):
    """分镜的版本快照，最新在前。"""
    return await svc.list_scene_versions(db, shot_id)


@router.get("/{shot_id}/versions/{version}", response_model=SceneVersionOut)
async def get_scene_version(shot_id: str, version: int, db: AsyncSession = Depends(get_db)):
    return await svc.get_scene_version(db, shot_id, version)


@router.post(
    "/{shot_id}/versions/{version}/restore",
    response_model=ShotOut,
    dependencies=[Depends(ensure_shot_project_idle)],
)
async def restore_scene_version(shot_id: str, version: int, db: AsyncSession = Depends(get_db)):
    """把分镜场景恢复到指定版本；恢复本身也记一条版本，所以恢复可以再被撤销。"""
    return await svc.restore_scene_version(db, shot_id, version)


@router.post("/{shot_id}/render")
async def render_shot(shot_id: str, db: AsyncSession = Depends(get_db)):
    """单独渲染这一个分镜成 MP4（PRD §5.8.2 场景预览）。产物按内容哈希缓存。"""
    return await svc.render_shot_clip(db, shot_id)


@router.get("/{shot_id}/clip")
async def shot_clip(shot_id: str, digest: str, db: AsyncSession = Depends(get_db)):
    """取单独渲染的分镜片段（缓存文件流）。"""
    from fastapi.responses import FileResponse

    path = render_service.shots_cache_dir() / f"{shot_id}-{digest}.mp4"
    if not path.exists():
        raise HTTPException(status_code=404, detail="片段不存在或已清理，请重新渲染")
    return FileResponse(path, media_type="video/mp4", filename=f"{shot_id}.mp4")


@router.post(
    "/{shot_id}/render-media",
    response_model=ShotOut,
    dependencies=[Depends(ensure_shot_project_idle)],
)
async def render_shot_media(shot_id: str, db: AsyncSession = Depends(get_db)):
    """渲染（或从缓存取）场景里带 manim 的视频片段并回填 src。参数没变的片段不会重复渲染。"""
    return await svc.render_shot_media(db, shot_id)


@router.post(
    "/{shot_id}/tts",
    response_model=ShotOut,
    dependencies=[Depends(ensure_shot_project_idle)],
)
async def tts_shot(
    shot_id: str, payload: TTSRequest | None = None, db: AsyncSession = Depends(get_db)
):
    return await svc.tts_shot(
        db,
        shot_id,
        payload.voice if payload else None,
        payload.style if payload else None,
        payload.rate if payload else None,
    )


@router.get("/{shot_id}/audio")
async def get_shot_audio(shot_id: str, db: AsyncSession = Depends(get_db)):
    shot = await svc.get_shot(db, shot_id)
    if not shot.audio_key:
        raise ValueError("该分镜还没有配音")
    storage = get_storage()
    stat = storage.stat(shot.audio_key)
    return StreamingResponse(
        storage.open_stream(shot.audio_key),
        media_type="audio/mpeg",
        headers={"Content-Length": str(stat.size), "Cache-Control": "no-store"},
    )
