"""论文解析（PRD §5.2.1 / 第三阶段）：PDF 上传 → 提取文本 → 创作简报（核心技术点）。"""

import pytest

from app.core.paper import (
    PAPER_TEXT_LIMIT,
    PaperParseError,
    clean_paper_text,
    is_pdf_bytes,
    paper_excerpt,
)
from app.services.papers import extract_pdf_markdown

FIXTURE_PDF = "tests/fixtures/paper-sample.pdf"


def test_is_pdf_bytes_checks_magic() -> None:
    assert is_pdf_bytes(b"%PDF-1.4 rest")
    assert not is_pdf_bytes(b"MZ\x90\x00executable")
    assert not is_pdf_bytes(b"")


def test_clean_paper_text_repairs_hyphenated_linebreaks_and_squeezes() -> None:
    dirty = "Gradient de-\nscent is a first-\norder method.\r\n\n\n\nNext   paragraph."
    assert clean_paper_text(dirty) == (
        "Gradient descent is a firstorder method.\n\nNext paragraph."
    )


def test_paper_excerpt_truncates_with_notice() -> None:
    assert paper_excerpt("短文本") == "短文本"
    long = "x" * (PAPER_TEXT_LIMIT + 100)
    excerpt = paper_excerpt(long)
    assert excerpt.startswith("x" * 10)
    assert "只截取前" in excerpt


def test_extract_pdf_markdown_rejects_non_pdf_and_oversize() -> None:
    with pytest.raises(PaperParseError, match="不是 PDF"):
        extract_pdf_markdown(b"MZ not a pdf")
    with pytest.raises(PaperParseError, match="超过"):
        extract_pdf_markdown(b"%PDF" + b"x" * (31 * 1024 * 1024))


def test_extract_pdf_markdown_returns_clean_text() -> None:
    """假实现（conftest）下返回 fixture 的已知文本；真实 Docling 解析由人工验收覆盖。"""
    data = open(FIXTURE_PDF, "rb").read()
    text, pages = extract_pdf_markdown(data)
    assert pages == 2
    assert "Gradient Descent" in text
    assert "momentum and adaptive learning rates" in text
