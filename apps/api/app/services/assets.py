"""项目素材（PRD §5 素材库 P0）：上传、列表、设为封面、删除。

素材是对象存储里的原文件 + 一行元数据。场景通过 `media://<key>` 引用它，
预览、导出、安装到成片目录都走既有的媒体引用链路（app/core/media.py、
app/services/render.py），这里不另写一套。
"""

from __future__ import annotations

import asyncio
import json
import logging
import subprocess
import tempfile
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.assets import (
    AssetKind,
    AssetValidationError,
    MiB,
    asset_key,
    display_name,
    kind_for,
    thumb_key_for,
    verify_signature,
)
from app.core.config import get_settings
from app.core.media import guess_content_type, media_refs
from app.models import Asset, Project, Shot
from app.services.projects import NotFoundError, get_project
from app.services.storage import get_storage

logger = logging.getLogger(__name__)

READ_CHUNK = 1 * MiB
THUMBNAIL_WIDTH = 480


class AssetTooLargeError(AssetValidationError):
    """超过该类素材的大小上限（HTTP 413）。"""


class AssetInUseError(Exception):
    """素材仍被分镜场景或项目背景音乐引用，不能删除（HTTP 409）。"""

    def __init__(self, usages: list[Shot], note: str | None = None) -> None:
        super().__init__(note or "素材仍被分镜引用")
        self.note = note
        # (分镜 id, 分镜标题, 顺序)：告诉用户是哪几个分镜在用，便于先去解除引用。
        self.usages = [
            {"id": shot.id, "title": shot.title, "order": shot.order_index} for shot in usages
        ]

    @property
    def message(self) -> str:
        if self.note:
            return self.note
        titles = "、".join(
            f"{item['order'] + 1:02d} {item['title'] or '未命名分镜'}" for item in self.usages
        )
        return f"素材仍被 {len(self.usages)} 个分镜引用（{titles}），请先在这些分镜里移除或替换它"


@dataclass(frozen=True)
class MediaInfo:
    width: int | None = None
    height: int | None = None
    """时长（秒），仅音视频。"""
    duration: float | None = None


def probe_media(path: Path) -> MediaInfo:
    """用 ffprobe 读宽高与时长。读不到不算失败：元数据只是用来给插入画布时定尺寸。"""
    result = subprocess.run(
        [
            get_settings().ffprobe_bin,
            "-v",
            "error",
            "-show_entries",
            "stream=width,height:format=duration",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if result.returncode != 0:
        return MediaInfo()
    try:
        data = json.loads(result.stdout or "{}")
    except ValueError:
        return MediaInfo()
    streams = [stream for stream in data.get("streams") or [] if stream.get("width")]
    first = streams[0] if streams else {}
    try:
        duration = float((data.get("format") or {}).get("duration"))
    except (TypeError, ValueError):
        duration = None
    # JPEG 这类图片的 format.duration 是 "0.000000"：没有时长就是没有，别把 0 当成时长存下来。
    return MediaInfo(
        width=first.get("width"),
        height=first.get("height"),
        duration=duration if duration and duration > 0 else None,
    )


def make_thumbnail(path: Path, out_path: Path, *, kind: str) -> bool:
    """生成 JPEG 缩略图（视频取第 0.5 秒那一帧）。失败返回 False：缩略图不该让上传失败。"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    seek = ["-ss", "0.5"] if kind == "video" else []
    result = subprocess.run(
        [
            get_settings().ffmpeg_bin,
            "-y",
            "-loglevel",
            "error",
            *seek,
            "-i",
            str(path),
            "-frames:v",
            "1",
            # 小图不放大；-2 保证高度为偶数。
            "-vf",
            f"scale=min({THUMBNAIL_WIDTH}\\,iw):-2",
            "-q:v",
            "4",
            str(out_path),
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    return result.returncode == 0 and out_path.exists()


async def _spill(upload: UploadFile, target: Path, kind: AssetKind) -> int:
    """把上传流落到临时文件，边写边计大小：超过上限立刻停止，不把整个文件读完再拒绝。"""
    size = 0
    with target.open("wb") as handle:
        while chunk := await upload.read(READ_CHUNK):
            size += len(chunk)
            if size > kind.max_bytes:
                raise AssetTooLargeError(
                    f"文件超过{kind.label}素材的大小上限（{kind.max_bytes // MiB} MB）"
                )
            handle.write(chunk)
    if size == 0:
        raise AssetValidationError("上传的文件是空的")
    return size


def _thumb_key(key: str) -> str:
    return thumb_key_for(key)


async def create_asset(db: AsyncSession, project_id: str, upload: UploadFile) -> Asset:
    project = await get_project(db, project_id)
    filename = upload.filename or ""
    kind = kind_for(filename)
    key = asset_key(project.id, uuid.uuid4().hex[:12], filename)
    content_type = guess_content_type(key)
    storage = get_storage()
    with tempfile.TemporaryDirectory(prefix="vm-asset-") as tmp:
        # 落盘时保留原后缀：探测与缩略图都按它判断是图片、视频还是音频。
        local = Path(tmp) / f"upload.{key.rsplit('.', 1)[1]}"
        size = await _spill(upload, local, kind)
        # 只看文件头，不解析整个文件。
        verify_signature(kind, local.read_bytes()[:16])
        info = await asyncio.to_thread(probe_media, local)
        thumb_key: str | None = None
        if kind.name != "audio":
            thumb = Path(tmp) / "thumb.jpg"
            if await asyncio.to_thread(make_thumbnail, local, thumb, kind=kind.name):
                thumb_key = _thumb_key(key)
                await asyncio.to_thread(storage.put_file, thumb_key, thumb, "image/jpeg")
        await asyncio.to_thread(storage.put_file, key, local, content_type)
    asset = Asset(
        project_id=project.id,
        kind=kind.name,
        name=display_name(filename),
        key=key,
        thumb_key=thumb_key,
        content_type=content_type,
        size=size,
        width=info.width,
        height=info.height,
        # 图片没有时长，哪怕探测工具给了一个 0。
        duration=info.duration if kind.name != "image" else None,
    )
    db.add(asset)
    await db.commit()
    await db.refresh(asset)
    return asset


async def get_asset(db: AsyncSession, asset_id: str) -> Asset:
    asset = (await db.execute(select(Asset).where(Asset.id == asset_id))).scalar_one_or_none()
    if asset is None:
        raise NotFoundError("素材不存在")
    return asset


async def list_assets(db: AsyncSession, project_id: str) -> list[Asset]:
    await get_project(db, project_id)
    stmt = select(Asset).where(Asset.project_id == project_id).order_by(Asset.created_at)
    return list((await db.execute(stmt)).scalars())


def find_usages(shots: Iterable[Shot], key: str) -> list[Shot]:
    """当前场景里引用了这个对象的分镜（历史版本里的引用不算：恢复到旧版本时画面会提示素材缺失）。"""
    return [shot for shot in shots if key in media_refs(shot.scene or {})]


async def set_cover(db: AsyncSession, asset_id: str) -> Project:
    asset = await get_asset(db, asset_id)
    if asset.kind != "image":
        raise AssetValidationError("只有图片素材可以设为项目封面")
    project = await get_project(db, asset.project_id)
    # 缩略图已是卡片尺寸的 JPEG，比原图更适合做封面。
    project.cover_key = asset.thumb_key or asset.key
    await db.commit()
    await db.refresh(project)
    return project


async def delete_asset(db: AsyncSession, asset_id: str) -> None:
    asset = await get_asset(db, asset_id)
    project = await get_project(db, asset.project_id, with_shots=True)
    usages = find_usages(project.shots, asset.key)
    if usages:
        raise AssetInUseError(usages)
    if (project.music or {}).get("key") == asset.key:
        raise AssetInUseError([], "素材正被项目用作背景音乐，请先在时间轴的音乐设置里移除它")
    if project.cover_key in (asset.key, asset.thumb_key):
        project.cover_key = None
    keys = [key for key in (asset.key, asset.thumb_key) if key]
    await db.delete(asset)
    await db.commit()
    # 对象在提交之后再删：先删对象而后提交失败的话，记录还在、文件已经没了。
    for key in keys:
        try:
            await asyncio.to_thread(get_storage().delete, key)
        except Exception:
            # 记录已删除；对象留在存储里只是占空间，不该让接口报错。
            logger.warning("删除素材对象失败：%s", key, exc_info=True)
