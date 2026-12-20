"""论文解析（PRD §5.2.1 / 第三阶段）：PDF 上传 → 提取文本 → 创作简报（核心技术点）。

上传的魔数与大小校验在路由的流式落盘里（integration 覆盖）；Docling 解析不真跑
（conftest 假实现 + 人工验收），这里测纯逻辑与转换器的进程内缓存。
"""

from app.core.paper import (
    PAPER_TEXT_LIMIT,
    clean_paper_text,
    is_pdf_bytes,
    paper_excerpt,
)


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


def test_pdf_head_matches_magic() -> None:
    from app.services.papers import is_pdf_head

    assert is_pdf_head(b"%PDF-1.7 rest of the file")
    assert not is_pdf_head(b"MZ executable")
    assert not is_pdf_head(b"")


def test_converter_is_cached_per_process(monkeypatch) -> None:
    """DocumentConverter 单例：布局模型只加载一次，重复调用不重建。"""
    import app.services.papers as papers_service

    constructions = []

    def fake_factory():
        constructions.append(1)
        return object()

    monkeypatch.setattr(papers_service, "_new_converter", fake_factory)
    monkeypatch.setattr(papers_service, "_converter", None)
    assert papers_service._get_converter() is papers_service._get_converter()
    assert len(constructions) == 1


def test_extract_pdf_file_wraps_docling_failures(monkeypatch) -> None:
    """Docling 的任意异常包成 PaperParseError（路由映射 400），不裸抛。"""
    from pathlib import Path

    import app.services.papers as papers_service
    from app.core.paper import PaperParseError

    class FailingConverter:
        def convert(self, path):
            raise RuntimeError("some docling crash")

    monkeypatch.setattr(papers_service, "_get_converter", lambda: FailingConverter())
    try:
        papers_service.extract_pdf_file(Path("x.pdf"))
    except PaperParseError as error:
        assert "RuntimeError" in str(error)
    else:
        raise AssertionError("应抛 PaperParseError")
