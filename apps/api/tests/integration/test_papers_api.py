"""论文解析路由（第三阶段）：POST /api/papers/extract 上传 PDF 提取创作简报。"""

from fastapi import status
from httpx import AsyncClient

FIXTURE_PDF = "tests/fixtures/paper-sample.pdf"


async def test_extract_paper_returns_brief_with_core_points(client: AsyncClient) -> None:
    data = open(FIXTURE_PDF, "rb").read()
    response = await client.post(
        "/api/papers/extract",
        files={"file": ("paper-sample.pdf", data, "application/pdf")},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["pages"] == 2
    assert body["text_chars"] > 0
    assert "Gradient Descent" in body["excerpt"]
    assert body["llm_provider"] == "mock"
    # 创作简报的字段齐全：主题、受众、时长、重点（核心技术点）、表达方式。
    brief = body["brief"]
    assert brief["topic"]
    assert brief["audience"]
    assert brief["target_duration"] >= 30
    assert isinstance(brief["focus_points"], list)
    assert brief["tone"] in ("技术科普", "技术讲解", "实操教程", "深度解析")


async def test_extract_paper_rejects_non_pdf(client: AsyncClient) -> None:
    response = await client.post(
        "/api/papers/extract",
        files={"file": ("evil.pdf", b"MZ executable bytes", "application/pdf")},
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "不是 PDF" in response.json()["detail"]


async def test_extract_paper_rejects_oversize_and_cleans_temp(
    client: AsyncClient, monkeypatch
) -> None:
    """上传流式落盘时先检大小上限：超限 400，临时文件不留残骸（回归：无界读取）。"""
    import app.api.papers as papers_route
    from app.services import render as render_service

    monkeypatch.setattr(papers_route, "PAPER_MAX_BYTES", 64)
    data = b"%PDF-1.7 oversized content" * 10
    response = await client.post(
        "/api/papers/extract",
        files={"file": ("big.pdf", data, "application/pdf")},
    )
    assert response.status_code == 400
    assert "大小上限" in response.json()["detail"]

    papers_tmp = render_service.renders_root() / "tmp" / "papers"
    assert papers_tmp.exists()
    assert list(papers_tmp.iterdir()) == [], "超限上传不能在临时目录留下残留文件"


async def test_extract_paper_rejects_empty_upload(client: AsyncClient) -> None:
    response = await client.post(
        "/api/papers/extract",
        files={"file": ("empty.pdf", b"", "application/pdf")},
    )
    assert response.status_code == 400
    assert "不是 PDF" in response.json()["detail"]


async def test_extract_paper_does_not_block_event_loop(client: AsyncClient, monkeypatch) -> None:
    """Docling 解析在线程池里跑（asyncio.to_thread）：解析卡住时事件循环仍能服务其他请求。"""
    import asyncio
    import threading

    from app.services import papers as papers_service

    release = threading.Event()
    parse_started = threading.Event()

    def blocking_extract(path):
        parse_started.set()
        assert release.wait(timeout=5), "解析未被放行"
        return "text", 1

    monkeypatch.setattr(papers_service, "extract_pdf_file", blocking_extract)
    data = open(FIXTURE_PDF, "rb").read()
    parse_task = asyncio.create_task(
        client.post("/api/papers/extract", files={"file": ("paper.pdf", data, "application/pdf")})
    )
    # 等解析真正进入（线程池里的）阻塞段，不阻塞事件循环本身。
    await asyncio.to_thread(parse_started.wait, 5)
    # 解析还卡着：事件循环要能立刻响应另一个请求（同步解析会卡死到这里）。
    other = await asyncio.wait_for(client.get("/api/health"), timeout=1)
    assert other.status_code == 200

    release.set()
    response = await asyncio.wait_for(parse_task, timeout=5)
    assert response.status_code == 200
