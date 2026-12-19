"""媒体流端点：整段返回、Range（视频拖动进度条依赖）、越界与不存在。存储换成内存实现。"""

import io
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient

import app.api.media as media_api
from app.core.media import MEDIA_SCHEME

PAYLOAD = bytes(range(256)) * 8  # 2048 字节


class _FakeStorage:
    def stat(self, key: str):
        if key != "manim/gd/abc.mp4":
            # minio 的 S3Error 签名：(response, code, message, resource, request_id, host_id)。
            raise media_api.S3Error(
                None, "NoSuchKey", "The specified key does not exist.", key, "", ""
            )
        return SimpleNamespace(size=len(PAYLOAD))

    def open_stream(self, key: str, *, offset: int = 0, length: int | None = None):
        data = PAYLOAD[offset : None if length is None else offset + length]
        stream = io.BytesIO(data)
        stream.release_conn = lambda: None
        return stream


@pytest.fixture
async def media_client(monkeypatch) -> AsyncClient:
    monkeypatch.setattr(media_api, "get_storage", lambda: _FakeStorage())
    from app.main import app

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


async def test_returns_whole_object_with_range_advertisement(media_client: AsyncClient) -> None:
    response = await media_client.get(
        f"/api/media/{MEDIA_SCHEME}manim/gd/abc.mp4".replace("media://", "")
    )
    assert response.status_code == 200
    assert response.content == PAYLOAD
    assert response.headers["content-type"].startswith("video/mp4")
    assert response.headers["content-length"] == str(len(PAYLOAD))
    assert response.headers["accept-ranges"] == "bytes"


async def test_serves_byte_ranges_for_video_seeking(media_client: AsyncClient) -> None:
    response = await media_client.get(
        "/api/media/manim/gd/abc.mp4", headers={"Range": "bytes=1024-1535"}
    )
    assert response.status_code == 206
    assert response.content == PAYLOAD[1024:1536]
    assert response.headers["content-range"] == f"bytes 1024-1535/{len(PAYLOAD)}"
    assert response.headers["content-length"] == "512"

    open_ended = await media_client.get(
        "/api/media/manim/gd/abc.mp4", headers={"Range": "bytes=2000-"}
    )
    assert open_ended.status_code == 206
    assert open_ended.content == PAYLOAD[2000:]


async def test_unsatisfiable_range_and_missing_object(media_client: AsyncClient) -> None:
    too_far = await media_client.get(
        "/api/media/manim/gd/abc.mp4", headers={"Range": "bytes=9999-"}
    )
    assert too_far.status_code == 416
    assert too_far.headers["content-range"] == f"bytes */{len(PAYLOAD)}"

    missing = await media_client.get("/api/media/nope/missing.mp4")
    assert missing.status_code == 404
