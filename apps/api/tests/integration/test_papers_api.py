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
