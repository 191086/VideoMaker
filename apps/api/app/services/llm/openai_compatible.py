from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence

import httpx

from app.services.llm import LLMError, _user_content, extract_json

logger = logging.getLogger(__name__)

_RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class LLMRequestError(LLMError):
    """LLM HTTP 请求失败。"""


class OpenAICompatibleClient:
    """对接 OpenAI 兼容的 chat/completions 接口（默认智谱 GLM）。超时与 5xx/429 会带退避重试。"""

    provider = "openai_compatible"

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        timeout: float = 240.0,
        max_retries: int = 2,
        vision_model: str = "",
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._vision_model = vision_model
        self._max_retries = max_retries
        self._http = httpx.AsyncClient(timeout=timeout)

    # 账户限流（429）的窗口通常有几十秒：单独的退避序列。
    RATE_LIMIT_BACKOFF = (15.0, 30.0, 60.0)

    async def _post(self, body: dict) -> httpx.Response:
        backoff = 2.0
        last_error: Exception | None = None
        for attempt in range(self._max_retries + 1):
            try:
                response = await self._http.post(
                    f"{self._base_url}/chat/completions",
                    json=body,
                    headers={"Authorization": f"Bearer {self._api_key}"},
                )
            except httpx.HTTPError as error:
                last_error = error
                if attempt >= self._max_retries:
                    raise LLMRequestError(
                        f"LLM 请求失败：{error.__class__.__name__}: {error}"
                    ) from error
                logger.warning(
                    "LLM 请求异常（%s），%.0fs 后重试（%d/%d）",
                    error.__class__.__name__,
                    backoff,
                    attempt + 1,
                    self._max_retries,
                )
            else:
                if response.status_code not in _RETRYABLE_STATUS:
                    return response
                last_error = LLMRequestError(
                    f"LLM 返回 {response.status_code}：{response.text[:300]}"
                )
                if attempt >= self._max_retries:
                    raise last_error
                # 账户限流（429）的窗口通常有几十秒：改用更长的退避序列，
                # 2 秒级的短退避在限流窗口内只会白白消耗重试次数。
                if response.status_code == 429:
                    backoffs = self.RATE_LIMIT_BACKOFF
                    backoff = backoffs[min(attempt, len(backoffs) - 1)]
                logger.warning(
                    "LLM 返回 %d，%.0fs 后重试（%d/%d）",
                    response.status_code,
                    backoff,
                    attempt + 1,
                    self._max_retries,
                )
            await asyncio.sleep(backoff)
            backoff *= 2
        raise LLMRequestError(f"LLM 请求失败：{last_error}")

    async def complete_json(
        self,
        *,
        task: str,
        system: str,
        payload: dict,
        temperature: float = 0.4,
        images: Sequence[bytes] | None = None,
    ) -> dict:
        body = {
            # 带图片的请求（视觉评审）使用多模态模型；未单独配置时沿用主模型。
            "model": (self._vision_model or self._model) if images else self._model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": _user_content(payload, images)},
            ],
            "temperature": temperature,
        }
        response = await self._post(body)
        if response.status_code != 200:
            raise LLMRequestError(f"LLM 返回 {response.status_code}：{response.text[:300]}")
        data = response.json()
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as error:
            raise LLMRequestError(f"LLM 响应结构异常：{str(data)[:300]}") from error
        if not isinstance(content, str) or not content.strip():
            raise LLMRequestError("LLM 返回了空内容")
        return extract_json(content)
