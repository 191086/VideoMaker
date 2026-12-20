"""论文解析服务（第三阶段）：上传 PDF → Docling 解析 → 提取创作简报（核心技术点）。

PDF 解析交给 Docling（IBM 开源）：布局模型正确还原双栏阅读顺序、表格转 Markdown、
可选 OCR——论文解析不自己造轮子。这里只做编排：魔数与大小校验（core/paper）→
Docling 转出 Markdown → 清洗限长 → 导演的 brief 任务（kind="paper"）做核心技术点的
语义提取。Docling 依赖 torch 与布局模型权重，导入很重：函数内懒加载；测试走
conftest 的假实现（不下载权重、不推理），真实路径由人工验收覆盖。
"""

from __future__ import annotations

from app.core.paper import (
    PAPER_MAX_BYTES,
    PaperParseError,
    clean_paper_text,
    is_pdf_bytes,
)


def extract_pdf_markdown(data: bytes) -> tuple[str, int]:
    """PDF 字节 → (Markdown 正文, 页数)。魔数与大小在这里校验，解析交给 Docling。"""
    if not is_pdf_bytes(data):
        raise PaperParseError("文件不是 PDF（缺少 %PDF 头），请上传真正的论文文件")
    if len(data) > PAPER_MAX_BYTES:
        raise PaperParseError(f"PDF 超过 {PAPER_MAX_BYTES // (1024 * 1024)} MB 的大小上限")

    from io import BytesIO

    from docling.document_converter import DocumentConverter
    from docling_core.types.io import DocumentStream

    try:
        converter = DocumentConverter()
        result = converter.convert(DocumentStream(name="paper.pdf", stream=BytesIO(data)))
    except PaperParseError:
        raise
    except Exception as error:  # noqa: BLE001 - docling 对损坏文件的异常类型不稳定
        raise PaperParseError(f"PDF 解析失败：{error.__class__.__name__}: {error}") from error

    markdown = result.document.export_to_markdown()
    text = clean_paper_text(markdown)
    if not text.strip():
        raise PaperParseError("PDF 没有可提取的文本层（可能是扫描件），请开启 OCR 或换文字版论文")
    document = result.document
    pages = len(getattr(document, "pages", {}) or {})
    return text, pages
