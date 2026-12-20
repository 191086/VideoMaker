"""PDF 论文解析（PRD §5.2.1 / 第三阶段）：论文输入进入创作简报的纯逻辑层。

上传的 PDF 经 pypdf 逐页提取文本后，在这里做与模型无关的清洗（去跨行连字符、
压缩空白）与限长（论文很长，LLM 只吃摘要与正文开头）；魔数与大小校验也在这一层，
服务层只负责编排。技术点的语义提取由导演的 brief 任务完成（kind="paper"）。
"""

from __future__ import annotations

import re

PAPER_MAX_BYTES = 30 * 1024 * 1024
PAPER_TEXT_LIMIT = 20_000

_PDF_MAGIC = b"%PDF"


class PaperParseError(ValueError):
    """PDF 输入不合法（不是 PDF、超出大小、没有可提取的文本层）。"""


def is_pdf_bytes(data: bytes) -> bool:
    """PDF 魔数：只认文件头的 %PDF（改后缀的可执行文件在这里被拒）。"""
    return data[: len(_PDF_MAGIC)] == _PDF_MAGIC


def clean_paper_text(text: str) -> str:
    """把解析产物洗成连续正文：修跨行连词、压空白、压重复空行。

    论文排版常见的「atten-tion / gradient de-scent」跨行连字符先拼回去；
    Docling 输出的 Markdown 已带结构（标题 / 表格），这里只做无害的空白整理，
    不动 Markdown 的语法字符。
    """
    cleaned = text.replace("\r", "")
    # 行尾连字符 + 换行 + 小写开头：这是被排版拆开的同一个词。
    cleaned = re.sub(r"(\w)-\n(\w)", r"\1\2", cleaned)
    cleaned = re.sub(r"[ \t]+", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def paper_excerpt(text: str, limit: int = PAPER_TEXT_LIMIT) -> str:
    """交给提示词的论文文本：超长截断并注明（摘要与引言在开头，优先保留）。"""
    if len(text) <= limit:
        return text
    return f"{text[:limit]}\n\n（论文全文共 {len(text)} 字，这里只截取前 {limit} 字）"
