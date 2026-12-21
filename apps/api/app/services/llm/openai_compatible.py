from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Iterable, Sequence

import httpx

from app.services.llm import LLMError, _user_content, extract_json

logger = logging.getLogger(__name__)

_RETRYABLE_STATUS = {429, 500, 502, 503, 504}


def stream_content_lines(lines: Iterable[str]) -> str:
    """拼接 OpenAI 兼容 SSE 流里的 content：`data: {json}` 逐块取 delta.content，[DONE] 结束。

    非法 JSON / 空内容块忽略；这一步与网络无关，单独抽出来便于单测。
    """
    parts: list[str] = []
    for line in lines:
        text = line.strip()
        if not text.startswith("data:"):
            continue
        payload = text[len("data:") :].strip()
        if not payload or payload == "[DONE]":
            if payload == "[DONE]":
                break
            continue
        try:
            chunk = json.loads(payload)
        except ValueError:
            continue
        try:
            delta = chunk["choices"][0].get("delta") or {}
        except (KeyError, IndexError, TypeError):
            continue
        piece = delta.get("content")
        if isinstance(piece, str):
            parts.append(piece)
    return "".join(parts)


class LLMRequestError(LLMError):
    """LLM HTTP 请求失败。"""


class OpenAICompatibleClient:
    """对接 OpenAI 兼容的 chat/completions 接口（默认智谱 GLM）。

    请求走流式（stream=true）：read 超时只约束「两个数据块之间的间隔」，模型生成
    多久都不会超时——只有连接失败、服务端断流或持续不输出才会触发重试 / 报错。
    5xx/429 仍带退避重试（429 用限流专用的长序列）。
    """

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
        # 连接建立与块间隔的超时保留；不设整体超时——流式响应的总时长由生成速度决定。
        self._http = httpx.AsyncClient(
            timeout=httpx.Timeout(connect=60.0, read=timeout, write=60.0, pool=60.0)
        )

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
        body["stream"] = True
        content = await self._post_stream(body)
        if not content.strip():
            raise LLMRequestError("LLM 流式响应没有返回内容")
        return extract_json(content)

    async def _post_stream(self, body: dict) -> str:
        """流式请求 chat/completions 并拼接 content；失败按退避重试。

        read 超时只约束数据块之间的间隔（httpx 流式语义），模型持续输出就不会超时；
        连接失败、非 200 响应或零内容按可重试错误处理。
        """
        backoff = 2.0
        last_error: Exception | None = None
        for attempt in range(self._max_retries + 1):
            try:
                async with self._http.stream(
                    "POST",
                    f"{self._base_url}/chat/completions",
                    json=body,
                    headers={"Authorization": f"Bearer {self._api_key}"},
                ) as response:
                    if response.status_code != 200:
                        detail = (await response.aread()).decode(errors="replace")[:300]
                        last_error = LLMRequestError(f"LLM 返回 {response.status_code}：{detail}")
                        # 不可重试的状态直接失败；429/5xx 按退避重试（429 用长序列）。
                        retryable = response.status_code in _RETRYABLE_STATUS
                        if not retryable or attempt >= self._max_retries:
                            raise last_error
                        backoffs = self.RATE_LIMIT_BACKOFF
                        if response.status_code == 429:
                            backoff = backoffs[min(attempt, len(backoffs) - 1)]
                        logger.warning(
                            "LLM 返回 %d，%.0fs 后重试（%d/%d）",
                            response.status_code,
                            backoff,
                            attempt + 1,
                            self._max_retries,
                        )
                    else:
                        lines = [line async for line in response.aiter_lines()]
                        content = stream_content_lines(lines)
                        saw_done = any(line.strip() == "data: [DONE]" for line in lines)
                        if content.strip() and saw_done:
                            return content
                        # 断流：内容截断（没收到 [DONE]）或整段为空都按可重试处理——
                        # 拿截断的文本去解析只会得到误导性的语法错误。
                        if content.strip():
                            last_error = LLMRequestError("LLM 流式响应不完整（未收到结束标记）")
                        else:
                            last_error = LLMRequestError("LLM 流式响应没有返回内容")
                        if attempt >= self._max_retries:
                            raise last_error
                        logger.warning(
                            "%s，%.0fs 后重试（%d/%d）",
                            last_error,
                            backoff,
                            attempt + 1,
                            self._max_retries,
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
            await asyncio.sleep(backoff)
            backoff *= 2
        raise LLMRequestError(f"LLM 请求失败：{last_error}")
