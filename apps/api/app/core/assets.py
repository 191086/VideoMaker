"""素材上传校验（纯逻辑，无 I/O）：种类表、文件头签名、按文件名分类、对象 key 命名。

扩展名只说明用户打算上传什么，文件头才说明它实际是什么：两者对不上的文件不收，
避免把可执行文件或网页改个后缀放进媒体库（预览与成片都会原样加载它）。
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

MiB = 1024 * 1024


@dataclass(frozen=True)
class AssetKind:
    name: str
    label: str
    suffixes: tuple[str, ...]
    max_bytes: int
    """可接受的文件头签名类别（见 sniff_signature）。"""
    signatures: tuple[str, ...]


ASSET_KINDS: dict[str, AssetKind] = {
    "image": AssetKind(
        "image",
        "图片",
        ("png", "jpg", "jpeg", "webp", "gif"),
        15 * MiB,
        ("png", "jpeg", "webp", "gif"),
    ),
    "video": AssetKind("video", "视频", ("mp4", "webm", "mov"), 200 * MiB, ("mp4", "webm")),
    "audio": AssetKind(
        "audio", "音频", ("mp3", "wav", "m4a", "ogg"), 30 * MiB, ("mp3", "wav", "mp4", "ogg")
    ),
}
_SUFFIX_KIND = {suffix: kind for kind in ASSET_KINDS.values() for suffix in kind.suffixes}


class AssetValidationError(ValueError):
    """素材不合规：格式不支持、超过大小上限、内容与扩展名不符。"""


def sniff_signature(head: bytes) -> str | None:
    """按文件头识别格式类别；认不出返回 None。

    mp4 指 ISO 基础媒体容器（.mp4 / .mov / .m4a 都是它），是视频还是音频由扩展名决定。
    """
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "wav"
    if head[4:8] == b"ftyp":
        return "mp4"
    if head.startswith(b"\x1a\x45\xdf\xa3"):
        return "webm"
    if head.startswith(b"OggS"):
        return "ogg"
    # MP3：带 ID3 标签，或直接以 MPEG 音频帧同步字开头（AAC 裸流也是这个同步字，这里不收）。
    if head.startswith(b"ID3") or (len(head) >= 2 and head[0] == 0xFF and head[1] & 0xE6 == 0xE2):
        return "mp3"
    return None


def kind_for(filename: str) -> AssetKind:
    suffix = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    kind = _SUFFIX_KIND.get(suffix)
    if kind is None:
        supported = "、".join(
            f"{item.label}（{' / '.join(item.suffixes)}）" for item in ASSET_KINDS.values()
        )
        raise AssetValidationError(f"不支持的素材格式：仅支持 {supported}")
    return kind


def verify_signature(kind: AssetKind, head: bytes) -> None:
    found = sniff_signature(head)
    if found is None or found not in kind.signatures:
        raise AssetValidationError(f"文件内容不是{kind.label}，或与扩展名不符")


def display_name(filename: str) -> str:
    """用户可见的素材名：去掉路径，限制长度。"""
    name = re.split(r"[\\/]", filename.strip())[-1]
    return unicodedata.normalize("NFC", name)[:120] or "未命名素材"


def thumb_key_for(key: str) -> str:
    """素材缩略图的对象 key：在原文件名后加 `_thumb`，扩展名固定为 jpg。"""
    return f"{key.rsplit('.', 1)[0]}_thumb.jpg"


def asset_key(project_id: str, token: str, filename: str) -> str:
    """对象 key：`assets/<项目 id>/<随机串>_<清理过的文件名>`。

    key 不可变、内容唯一：同一个文件再传一次是另一条素材，正在引用旧素材的场景不受影响。
    文件名部分只保留文字、数字与 `._-`，与 media_file_name 的清理规则兼容；
    后缀保留原样（只把 jpeg 规范成 jpg），缩略图与 Content-Type 都按它推断。
    """
    kind_for(filename)
    suffix = filename.rsplit(".", 1)[-1].lower()
    stem = (
        re.sub(r"[^\w.-]+", "_", display_name(filename).rsplit(".", 1)[0]).strip("._")[:60]
        or "asset"
    )
    return f"assets/{project_id}/{token}_{stem}.{'jpg' if suffix == 'jpeg' else suffix}"
