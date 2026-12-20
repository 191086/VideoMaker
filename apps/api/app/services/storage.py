"""MinIO 对象存储（S3 兼容）。本地由 Docker Compose 启动，生产可切 S3。"""

from __future__ import annotations

import io
from functools import lru_cache

from minio import Minio

from app.core.config import get_settings


class Storage:
    def __init__(self) -> None:
        settings = get_settings()
        self._bucket = settings.minio_bucket
        self._client = Minio(
            settings.minio_endpoint,
            access_key=settings.minio_access_key,
            secret_key=settings.minio_secret_key,
            secure=settings.minio_secure,
        )

    def ensure_bucket(self) -> None:
        if not self._client.bucket_exists(self._bucket):
            self._client.make_bucket(self._bucket)

    def put_bytes(
        self, key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> str:
        self._client.put_object(
            self._bucket,
            key,
            io.BytesIO(data),
            length=len(data),
            content_type=content_type,
        )
        return key

    def put_file(self, key: str, path, content_type: str = "application/octet-stream") -> str:
        self._client.fput_object(self._bucket, key, str(path), content_type=content_type)
        return key

    def get_bytes(self, key: str) -> bytes:
        response = self._client.get_object(self._bucket, key)
        try:
            return response.read()
        finally:
            response.close()
            response.release_conn()

    def open_stream(self, key: str):
        return self._client.get_object(self._bucket, key)

    def stat(self, key: str):
        return self._client.stat_object(self._bucket, key)


@lru_cache
def get_storage() -> Storage:
    return Storage()
