"""设计令牌（PRD §7.2）：TS 与 Python 共用的唯一事实来源是
packages/scene-dsl/tokens/design-tokens.json。

TS 侧由 packages/scene-dsl/src/tokens.ts 读取，这里读取同一文件，
用于 LLM 输出的校验、布局原型的物化与 lint。不要在 Python 里另存一份令牌值。
"""

from __future__ import annotations

import json
import math
import re
from functools import lru_cache
from typing import Any

from app.core.config import get_settings

_TOKENS_FILE = "packages/scene-dsl/tokens/design-tokens.json"

DEFAULT_PALETTE = "emerald"
DEFAULT_FONT_SCALE = 1.0

_HEX_COLOR = re.compile(r"^#(?:[\da-fA-F]{3}|[\da-fA-F]{6}|[\da-fA-F]{8})$")
# 非颜色令牌、但合法的 CSS 关键字（例如 stroke: "none"）。
_COLOR_KEYWORDS = frozenset({"none", "transparent", "currentColor"})


@lru_cache
def design_tokens() -> dict[str, Any]:
    """原始令牌数据。进程内只读一次。"""
    path = get_settings().repo_root / _TOKENS_FILE
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def color_token_names() -> list[str]:
    return list(design_tokens()["color"])


def type_token_names() -> list[str]:
    return list(design_tokens()["type"])


def palette_names() -> list[str]:
    return list(design_tokens()["palettes"])


def is_color_token(value: str) -> bool:
    return value in design_tokens()["color"]


def is_type_token(value: str) -> bool:
    return value in design_tokens()["type"]


def is_color_value(value: str) -> bool:
    """颜色字段合法值：颜色令牌名、十六进制色值，或少数 CSS 关键字。"""
    return is_color_token(value) or bool(_HEX_COLOR.match(value)) or value in _COLOR_KEYWORDS


def color_token_help() -> str:
    return "、".join(color_token_names())


def type_token_help() -> str:
    return "、".join(type_token_names())


def _js_round(value: float) -> int:
    """与 JS 的 Math.round 一致（.5 远离零），避免两侧取整结果不同。"""
    return math.floor(value + 0.5)


def default_frame_name() -> str:
    """顶层令牌对应的画幅名：由默认画布的尺寸约分得到（1080×1920 → "9:16"）。"""
    width = int(design_tokens()["canvas"]["width"])
    height = int(design_tokens()["canvas"]["height"])
    divisor = math.gcd(width, height)
    return f"{width // divisor}:{height // divisor}"


def frame_of_canvas(canvas: dict[str, Any] | None) -> str | None:
    """画布对应的画幅名：尺寸与 frames 里某个画幅一致时用它，否则为 None（默认画幅）。"""
    if not canvas:
        return None
    for name, frame in design_tokens()["frames"].items():
        size = frame["canvas"]
        if size["width"] == canvas.get("width") and size["height"] == canvas.get("height"):
            return name
    return None


def frame_names() -> list[str]:
    """全部可用的输出比例（画幅），默认画幅在前。"""
    return [default_frame_name(), *design_tokens()["frames"]]


def canvas_sizes() -> dict[str, tuple[int, int]]:
    """输出比例 → 画布像素，顺序同 frame_names()。"""
    raw = design_tokens()
    sizes = {default_frame_name(): (raw["canvas"]["width"], raw["canvas"]["height"])}
    for name, frame in raw["frames"].items():
        sizes[name] = (frame["canvas"]["width"], frame["canvas"]["height"])
    return sizes


def resolve_tokens(
    style: dict[str, Any] | None, canvas: dict[str, Any] | None = None
) -> dict[str, Any]:
    """按场景的样式预设解析令牌（与 TS 的 createTokens 等价）。

    返回平铺的字典：color 已按配色合并，type 已按字号缩放换算，typeBase 是未缩放字阶。
    给出画布时按画幅切换画布、安全区、分区与布局原型的几何（frame 是画幅名）。
    """
    raw = design_tokens()
    frame = frame_of_canvas(canvas)
    frame_tokens = raw["frames"][frame] if frame else None
    palettes: dict[str, Any] = raw["palettes"]
    palette = style.get("palette") if style else None
    if palette not in palettes:
        palette = DEFAULT_PALETTE
    requested = style.get("fontScale", style.get("font_scale")) if style else None
    try:
        font_scale = float(requested) if requested is not None else DEFAULT_FONT_SCALE
    except (TypeError, ValueError):
        font_scale = DEFAULT_FONT_SCALE
    if not math.isfinite(font_scale) or font_scale <= 0:
        font_scale = DEFAULT_FONT_SCALE

    color = {name: spec["value"] for name, spec in raw["color"].items()}
    color.update(palettes[palette]["colors"])
    type_base = {name: spec["value"] for name, spec in raw["type"].items()}
    return {
        "palette": palette,
        "fontScale": font_scale,
        "color": color,
        "font": raw["font"],
        "type": {name: _js_round(value * font_scale) for name, value in type_base.items()},
        "typeBase": type_base,
        "lineHeight": raw["lineHeight"],
        "weight": raw["weight"],
        "space": raw["space"],
        "radius": raw["radius"],
        "stroke": raw["stroke"],
        "easing": raw["easing"],
        "duration": raw["duration"],
        "stagger": raw["stagger"],
        "density": raw["density"],
        "motion": raw["motion"],
        "canvas": frame_tokens["canvas"] if frame_tokens else raw["canvas"],
        "safeArea": frame_tokens["safeArea"] if frame_tokens else raw["safeArea"],
        "zones": frame_tokens["zones"] if frame_tokens else raw["zones"],
        "frame": frame or default_frame_name(),
        "layouts": frame_tokens["layouts"] if frame_tokens else raw["layouts"],
    }


def resolve_color(value: Any, tokens: dict[str, Any]) -> Any:
    """颜色令牌名 → 色值；其他值原样返回。"""
    if not isinstance(value, str):
        return value
    return tokens["color"].get(value, value)


def resolve_font_size(value: Any, tokens: dict[str, Any]) -> Any:
    """字阶令牌名 → 像素；数字原样返回，未知名称返回 None。"""
    if not isinstance(value, str):
        return value
    return tokens["type"].get(value)
