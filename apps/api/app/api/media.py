"""媒体流端点：按对象 key 流式返回 MinIO 里的图片 / 音频 / 视频，支持 HTTP Range。

画布预览里的 video / image 元素通过 `media://key` 引用媒体库，宿主把它解析到本端点。
视频拖动进度条需要 Range 请求（206），否则浏览器只能整段下载后再定位。
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import Response, StreamingResponse
from minio.error import S3Error

from app.core.media import guess_content_type
from app.services.projects import NotFoundError
from app.services.storage import get_storage

router = APIRouter(prefix="/api/media", tags=["media"])

_RANGE = re.compile(r"^bytes=(\d*)-(\d*)$")


def parse_range(header: str | None, size: int) -> tuple[int, int] | None:
    """解析单段 Range 头，返回 [start, end]（闭区间，字节）。

    没有 Range 头时返回 None（整段 200）；无法满足（起点越界）时抛 ValueError（416）。
    """
    if not header:
        return None
    match = _RANGE.match(header.strip())
    if not match or not any(match.groups()):
        raise ValueError("Range 格式无效")
    start_text, end_text = match.groups()
    if not start_text:
        # bytes=-500：最后 500 字节。
        suffix = int(end_text)
        if suffix <= 0:
            raise ValueError("Range 长度必须大于 0")
        return (max(0, size - suffix), size - 1) if size > 0 else (0, -1)
    start = int(start_text)
    end = min(int(end_text), size - 1) if end_text else size - 1
    if start >= size or start > end:
        raise ValueError("Range 超出对象长度")
    return start, end


def _stream(response: Any) -> Iterator[bytes]:
    """把 MinIO 的响应转成字节流，并在结束后归还连接。"""
    try:
        for chunk in response:
            if chunk:
                yield chunk
    finally:
        response.close()
        # release_conn 是 MinIO（urllib3）响应特有的：把连接还给连接池；其它流对象没有这个方法。
        release = getattr(response, "release_conn", None)
        if callable(release):
            release()


@router.get("/{key:path}")
async def get_media(key: str, request: Request) -> Response:
    storage = get_storage()
    try:
        size = int(storage.stat(key).size)
    except S3Error as error:
        if error.code in ("NoSuchKey", "NoSuchObject"):
            raise NotFoundError("媒体不存在") from error
        raise
    content_type = guess_content_type(key)
    common = {"Accept-Ranges": "bytes", "Cache-Control": "no-store"}

    try:
        byte_range = parse_range(request.headers.get("range"), size)
    except ValueError as error:
        return Response(
            status_code=416,
            headers={**common, "Content-Range": f"bytes */{size}"},
            content=str(error),
        )
    if byte_range is None:
        return StreamingResponse(
            _stream(storage.open_stream(key)),
            media_type=content_type,
            headers={**common, "Content-Length": str(size)},
        )
    start, end = byte_range
    length = end - start + 1
    return StreamingResponse(
        _stream(storage.open_stream(key, offset=start, length=length)),
        status_code=206,
        media_type=content_type,
        headers={
            **common,
            "Content-Length": str(length),
            "Content-Range": f"bytes {start}-{end}/{size}",
        },
    )
