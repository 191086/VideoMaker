"""Manim 模板片段：模板清单与按参数渲染。片段进对象存储，场景经 `media://key` 引用。"""

from fastapi import APIRouter

from app.schemas.api import ManimClipOut, ManimRenderRequest
from app.services import manim as svc

router = APIRouter(prefix="/api/manim", tags=["manim"])


@router.get("/templates")
async def list_templates() -> list[dict]:
    """内置模板与各自的参数 Schema（类型、默认值、取值范围）。"""
    return svc.template_catalog()


@router.post("/render", response_model=ManimClipOut)
async def render_template(payload: ManimRenderRequest) -> ManimClipOut:
    clip = await svc.ensure_clip(payload.template, payload.params, payload.duration, style=None)
    return ManimClipOut(
        key=clip.key, src=clip.src, duration=clip.duration, width=clip.width, height=clip.height
    )
