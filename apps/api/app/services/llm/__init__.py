"""LLM 客户端抽象：OpenAI 兼容接口（GLM 等）与用于开发/测试的 Mock。"""

from __future__ import annotations

import base64
import json
from collections.abc import Sequence
from typing import Protocol

from app.core.config import get_settings


class LLMError(Exception):
    """LLM 调用失败（网络、鉴权、限流等）。"""


class LLMParseError(LLMError):
    """LLM 输出不是合法 JSON。"""


class LLMClient(Protocol):
    provider: str

    async def complete_json(
        self,
        *,
        task: str,
        system: str,
        payload: dict,
        temperature: float = 0.4,
        images: Sequence[bytes] | None = None,
    ) -> dict: ...


def extract_json(text: str) -> dict:
    """从模型输出中提取第一个 JSON 对象，容忍 ```json 代码块与前后说明文字。"""
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = stripped.strip("`")
        if stripped.lower().startswith("json"):
            stripped = stripped[4:]
    start = stripped.find("{")
    end = stripped.rfind("}")
    if start == -1 or end <= start:
        raise LLMParseError(f"LLM 输出中没有 JSON 对象：{text[:200]!r}")
    try:
        data = json.loads(stripped[start : end + 1])
    except json.JSONDecodeError as error:
        raise LLMParseError(f"LLM 输出的 JSON 无法解析：{error}") from error
    if not isinstance(data, dict):
        raise LLMParseError("LLM 输出的 JSON 不是对象")
    return data


def _user_message(payload: dict) -> str:
    return (
        "输入数据（JSON）：\n```json\n"
        f"{json.dumps(payload, ensure_ascii=False, indent=1)}\n```\n\n"
        "请只输出一个 JSON 对象，不要输出任何其他文字。"
    )


def _user_content(payload: dict, images: Sequence[bytes] | None) -> str | list[dict]:
    """有图片时返回多模态 content parts（OpenAI 兼容格式，PNG 以 base64 内嵌），否则纯文本。"""
    text = _user_message(payload)
    if not images:
        return text
    parts: list[dict] = [{"type": "text", "text": text}]
    for png in images:
        encoded = base64.b64encode(png).decode()
        parts.append(
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{encoded}"}}
        )
    return parts


def resolve_provider_name() -> str:
    """按配置解析导演来源名（openai_compatible / mock），不构造客户端。

    写 provider 字段（建项目）只需要这个名字：构造真实客户端会创建一个没人关闭的
    httpx.AsyncClient，每次建项目泄漏一个连接池。
    """
    settings = get_settings()
    provider = settings.llm_provider
    if provider == "openai_compatible" or (provider == "auto" and settings.llm_api_key):
        return "openai_compatible"
    return "mock"


def get_llm() -> LLMClient:
    from app.services.llm.mock import MockLLMClient
    from app.services.llm.openai_compatible import OpenAICompatibleClient

    if resolve_provider_name() == "openai_compatible":
        settings = get_settings()
        return OpenAICompatibleClient(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
            model=settings.llm_model,
            timeout=settings.llm_timeout,
            max_retries=settings.llm_max_retries,
            vision_model=settings.llm_vision_model,
        )
    return MockLLMClient()
