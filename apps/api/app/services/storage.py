"""MinIO 对象存储（S3 兼容）。本地由 Docker Compose 启动，生产可切 S3。"""

from __future__ import annotations

import io
from functools import lru_cache

from minio import Minio
from minio.commonconfig import CopySource
from minio.error import S3Error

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

    def open_stream(self, key: str, *, offset: int = 0, length: int | None = None):
        """对象的字节流；给 offset / length 时只读这一段（HTTP Range 用）。

        调用方负责 close + release_conn。
        """
        return self._client.get_object(
            self._bucket, key, offset=offset, length=length if length is not None else 0
        )

    def stat(self, key: str):
        return self._client.stat_object(self._bucket, key)

    def exists(self, key: str) -> bool:
        try:
            self._client.stat_object(self._bucket, key)
        except S3Error as error:
            if error.code in ("NoSuchKey", "NoSuchObject"):
                return False
            raise
        return True

    def delete(self, key: str) -> None:
        """删除对象；不存在时静默返回。"""
        try:
            self._client.remove_object(self._bucket, key)
        except S3Error as error:
            if error.code not in ("NoSuchKey", "NoSuchObject"):
                raise

    def copy(self, source: str, target: str) -> str:
        """服务端复制对象（复制项目时用）：不经本机中转，大文件也只是一次元数据操作。"""
        self._client.copy_object(self._bucket, target, CopySource(self._bucket, source))
        return target


@lru_cache
def get_storage() -> Storage:
    return Storage()
