"""论文解析路由（第三阶段）：上传论文 PDF，提取正文与核心技术点进创作简报。"""

from __future__ import annotations

import asyncio
import os
import tempfile
from pathlib import Path

from fastapi import APIRouter, UploadFile

from app.core.paper import PAPER_MAX_BYTES, PaperParseError, paper_excerpt
from app.services import papers as papers_service
from app.services import render as render_service
from app.services.director import Director
from app.services.llm import get_llm

router = APIRouter(prefix="/api/papers", tags=["papers"])

# 流式落盘的分块大小：上传不再整体读进内存，边收边写、边检大小上限。
_CHUNK_BYTES = 1024 * 1024


@router.post("/extract")
async def extract_paper(file: UploadFile):
    """上传论文 PDF：提取正文文本 + 调导演提取创作要求（核心技术点 / 受众 / 时长）。

    不落库——提取结果直接填充前端的项目创建表单，用户确认后走正常建项目流程。
    上传流式写入临时文件（魔数在首块核对、大小边收边检），Docling 解析放进线程池，
    不阻塞事件循环。
    """
    tmp_dir = render_service.renders_root() / "tmp" / "papers"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(suffix=".pdf", dir=tmp_dir)
    pdf_path = Path(name)
    size = 0
    try:
        with os.fdopen(fd, "wb") as sink:
            while chunk := await file.read(_CHUNK_BYTES):
                if size == 0 and not papers_service.is_pdf_head(chunk):
                    raise PaperParseError("文件不是 PDF（缺少 %PDF 头），请上传真正的论文文件")
                size += len(chunk)
                if size > PAPER_MAX_BYTES:
                    raise PaperParseError(
                        f"PDF 超过 {PAPER_MAX_BYTES // (1024 * 1024)} MB 的大小上限"
                    )
                sink.write(chunk)
        if size == 0:
            raise PaperParseError("文件不是 PDF（缺少 %PDF 头），请上传真正的论文文件")
        text, pages = await asyncio.to_thread(papers_service.extract_pdf_file, pdf_path)
        director = Director(get_llm())
        brief, origins, name_out = await director.extract_brief(
            kind="paper", content=paper_excerpt(text)
        )
        return {
            "pages": pages,
            "text_chars": len(text),
            "excerpt": paper_excerpt(text, 1200),
            "brief": brief,
            "origins": origins,
            "name": name_out,
            "llm_provider": director.provider,
        }
    finally:
        pdf_path.unlink(missing_ok=True)
