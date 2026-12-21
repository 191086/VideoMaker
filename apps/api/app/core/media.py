"""媒体引用：`media://<对象 key>` 指向对象存储（MinIO）里的图片、音频、视频。

与 packages/animation/src/video.ts 保持等价：宿主在渲染前把引用解析成可用地址——
画布预览走 `/api/media/{key}` 流式端点，Remotion 成片走 public/media 下的静态文件。
"""

from __future__ import annotations

import re

MEDIA_SCHEME = "media://"

# 与 TS 侧 mediaFileName 的 [^\p{L}\p{N}._-] 等价：\w 在 Unicode 模式下覆盖中英文文字与数字。
_UNSAFE = re.compile(r"[^\w.-]+", re.UNICODE)


def is_media_ref(src: str | None) -> bool:
    return isinstance(src, str) and src.startswith(MEDIA_SCHEME)


def media_key(src: str) -> str:
    """去掉 media:// 前缀后的对象 key；不是媒体引用时原样返回。"""
    return src[len(MEDIA_SCHEME) :] if is_media_ref(src) else src


def media_file_name(key: str) -> str:
    """对象 key 落成文件名：路径分隔符压成 `__`，其余非常规字符压成 `_`。

    与 TS 侧的 mediaFileName 等价：成片渲染按同一条规则找到导出任务放好的文件。
    """
    return "__".join(_UNSAFE.sub("_", segment) for segment in key.split("/"))


def media_refs(scene: dict) -> list[str]:
    """场景里 image / video 元素引用的对象 key（去重，保持出现顺序）。"""
    keys: list[str] = []
    for element in scene.get("elements") or []:
        if not isinstance(element, dict) or element.get("type") not in ("image", "video"):
            continue
        src = (element.get("props") or {}).get("src")
        if is_media_ref(src):
            key = media_key(src)
            if key and key not in keys:
                keys.append(key)
    return keys


def guess_content_type(key: str) -> str:
    """按对象 key 的后缀推断 Content-Type。"""
    suffix = key.rsplit(".", 1)[-1].lower() if "." in key else ""
    return {
        "mp4": "video/mp4",
        "webm": "video/webm",
        "mov": "video/quicktime",
        "mp3": "audio/mpeg",
        "wav": "audio/wav",
        "m4a": "audio/mp4",
        "png": "image/png",
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
        "gif": "image/gif",
        "webp": "image/webp",
        "svg": "image/svg+xml",
    }.get(suffix, "application/octet-stream")
