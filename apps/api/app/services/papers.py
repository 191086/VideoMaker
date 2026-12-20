"""论文解析服务（第三阶段）：上传 PDF → Docling 解析 → 提取创作简报（核心技术点）。

PDF 解析交给 Docling（IBM 开源）：布局模型正确还原双栏阅读顺序、表格转 Markdown、
可选 OCR——论文解析不自己造轮子。这里只做编排：路由先把上传流式落盘（魔数与大小
校验在那里），本模块把已落盘的文件转出 Markdown → 清洗限长，由导演的 brief 任务
（kind="paper"）做核心技术点的语义提取。Docling 依赖 torch 与布局模型权重，导入很
重：转换器函数内懒加载并在进程内缓存（权重只加载一次）；测试走 conftest 的假实现
（不下载权重、不推理），真实路径由人工验收覆盖。
"""

from __future__ import annotations

import threading
from pathlib import Path

from app.core.paper import (
    PaperParseError,
    clean_paper_text,
    is_pdf_bytes,
)

_converter = None
_converter_lock = threading.Lock()


def _new_converter():
    from docling.document_converter import DocumentConverter

    return DocumentConverter()


def _get_converter():
    """DocumentConverter 单例：首次调用加载布局模型，进程内复用（加载以秒计，不能每请求重建）。

    布局模型加载是重活且解析跑在线程池里：并发首请求加锁，只建一个转换器。
    """
    global _converter
    if _converter is None:
        with _converter_lock:
            if _converter is None:
                _converter = _new_converter()
    return _converter


def is_pdf_head(chunk: bytes) -> bool:
    """上传首块（至少 4 字节）的 PDF 魔数核对；流式落盘阶段在写盘前调用。"""
    return is_pdf_bytes(chunk)


def extract_pdf_file(path: Path) -> tuple[str, int]:
    """已落盘的 PDF 文件 → (Markdown 正文, 页数)。魔数与大小在路由的流式落盘阶段校验。"""
    try:
        result = _get_converter().convert(str(path))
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
