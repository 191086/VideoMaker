"""论文解析路由（第三阶段）：上传论文 PDF，提取正文与核心技术点进创作简报。"""

from __future__ import annotations

from fastapi import APIRouter, UploadFile

from app.core.paper import paper_excerpt
from app.services import papers as papers_service
from app.services.director import Director
from app.services.llm import get_llm

router = APIRouter(prefix="/api/papers", tags=["papers"])


@router.post("/extract")
async def extract_paper(file: UploadFile):
    """上传论文 PDF：提取正文文本 + 调导演提取创作要求（核心技术点 / 受众 / 时长）。

    不落库——提取结果直接填充前端的项目创建表单，用户确认后走正常建项目流程。
    """
    data = await file.read()
    text, pages = papers_service.extract_pdf_markdown(data)
    director = Director(get_llm())
    brief, origins, name = await director.extract_brief(kind="paper", content=paper_excerpt(text))
    return {
        "pages": pages,
        "text_chars": len(text),
        "excerpt": paper_excerpt(text, 1200),
        "brief": brief,
        "origins": origins,
        "name": name,
        "llm_provider": director.provider,
    }
