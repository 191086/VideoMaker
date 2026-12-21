"""内容输入与创作要求（PRD §5.2.1）：输入类型、创作要求的字段与规范化（纯逻辑，无 I/O）。

用户给一段主题、文字、文档、脚本、公式或代码，系统从中提取创作要求：技术主题、目标受众、预计时长、
内容重点、表达方式、输出比例。用户显式给出的字段与 AI 推断的字段分开记录（origin），
推断结果允许修改。
"""

from __future__ import annotations

import re
from typing import Literal

# 时长的范围与缺省值与策划共用一份：创作要求里的预计时长就是策划的目标时长。
from app.core.plan import DEFAULT_TARGET_DURATION, MAX_TARGET_DURATION, MIN_TARGET_DURATION

# 输出比例就是设计令牌里的画幅：每个画幅带自己的画布、安全区、分区与布局原型几何。
from app.core.tokens import canvas_sizes, default_frame_name, frame_names

InputKind = Literal["topic", "text", "markdown", "txt", "script", "formula", "code", "paper"]
INPUT_KINDS: tuple[str, ...] = (
    "topic",
    "text",
    "markdown",
    "txt",
    "script",
    "formula",
    "code",
)

INPUT_KIND_LABELS: dict[str, str] = {
    "topic": "技术主题",
    "text": "一段文字",
    "markdown": "Markdown",
    "txt": "TXT",
    "script": "已有视频脚本",
    "formula": "数学公式",
    "code": "Python / PyTorch 代码",
}

# 表达方式：策划与脚本的语气、详略都按它来。
TONES: tuple[str, ...] = ("技术科普", "技术讲解", "实操教程", "深度解析")

MAX_FOCUS_POINTS = 6
MAX_SOURCE_CHARS = 20000

Origin = Literal["explicit", "inferred"]
BRIEF_FIELDS: tuple[str, ...] = (
    "topic",
    "audience",
    "target_duration",
    "focus_points",
    "tone",
    "aspect_ratio",
)
BRIEF_FIELD_LABELS: dict[str, str] = {
    "topic": "技术主题",
    "audience": "目标受众",
    "target_duration": "预计时长",
    "focus_points": "内容重点",
    "tone": "表达方式",
    "aspect_ratio": "输出比例",
}

# 输出比例 → 画布像素；渲染管线支持的比例就是令牌里登记的全部画幅（竖屏 9:16、横屏 16:9）。
ASPECT_SIZES: dict[str, tuple[int, int]] = canvas_sizes()
SUPPORTED_RATIOS: tuple[str, ...] = tuple(frame_names())
DEFAULT_ASPECT_RATIO = default_frame_name()

_CN_DIGITS = {
    "零": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}
# 时长说法里的数量：阿拉伯数字，或「一 / 两 / 十 / 二十」这样的中文数词。
_NUMBER = r"(?:\d+(?:\.\d+)?|[零一二两三四五六七八九十]+)"
# 每条是 (正则, 把各捕获组换算成秒)。带单位的复合说法排在前面，免得「1 分 30 秒」只认出 1 分钟。


def _minutes_and_seconds(minutes: float, seconds: float) -> float:
    return minutes * 60 + seconds


def _plus_half_minute(minutes: float) -> float:
    return minutes * 60 + 30


def _half_minute() -> float:
    return 30


def _seconds(value: float) -> float:
    return value


def _minutes(value: float) -> float:
    return value * 60


_DURATION_PATTERNS = (
    (
        re.compile(rf"({_NUMBER})\s*(?:分钟|分)(?:钟)?\s*({_NUMBER})\s*(?:秒|s|sec|秒钟)"),
        _minutes_and_seconds,
    ),
    (re.compile(rf"({_NUMBER})\s*分半"), _plus_half_minute),
    (re.compile(r"半\s*(?:分钟|分)(?:钟)?"), _half_minute),
    (re.compile(rf"({_NUMBER})\s*(?:秒|s|sec|秒钟)"), _seconds),
    (re.compile(rf"({_NUMBER})\s*(?:分钟|分|min|minute)"), _minutes),
)


def _text(value: object, limit: int) -> str:
    return " ".join(value.split())[:limit] if isinstance(value, str) else ""


def _text_list(value: object, *, limit: int, item_limit: int) -> list[str]:
    items: list[str] = []
    for raw in value if isinstance(value, list) else []:
        item = _text(raw, item_limit)
        if item and item not in items:
            items.append(item)
        if len(items) >= limit:
            break
    return items


def _duration(value: object) -> int:
    try:
        duration = int(float(value))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return DEFAULT_TARGET_DURATION
    return min(MAX_TARGET_DURATION, max(MIN_TARGET_DURATION, duration))


def _number(text: str) -> float:
    """把时长说法里捕获到的数量换成数字：阿拉伯数字直接转，中文数词支持到「几十几」。"""
    if text[0].isdigit():
        return float(text)
    if "十" not in text:
        return float(_CN_DIGITS[text])
    tens, _, ones = text.partition("十")
    if len(text) > 2 or (tens and tens not in _CN_DIGITS) or (ones and ones not in _CN_DIGITS):
        raise ValueError(f"认不出的数词：{text}")
    return (_CN_DIGITS[tens] if tens else 1) * 10 + (_CN_DIGITS[ones] if ones else 0)


def guess_duration_seconds(text: str) -> int | None:
    """从一段话里找「90 秒」「1.5 分钟」「一分钟」「1 分 30 秒」这样的时长说法。

    找不到返回 None；0 不算时长（那是「没说」）。
    """
    for pattern, to_seconds in _DURATION_PATTERNS:
        found = pattern.search(text)
        if not found:
            continue
        seconds = to_seconds(*(_number(group) for group in found.groups()))
        if seconds > 0:
            return int(round(seconds))
    return None


def normalize_brief(brief: dict | None, *, explicit: dict | None = None) -> tuple[dict, dict]:
    """清洗创作要求，返回 (要求本身, 各字段来源)。

    brief 是 AI 推断的结果，explicit 是用户显式给出的字段：同名时以用户为准并记为 explicit，
    其余记为 inferred。两部分都缺的字段取缺省值，来源同样记为 inferred（用户没说，系统替他定的）。
    """
    data = brief if isinstance(brief, dict) else {}
    given = explicit if isinstance(explicit, dict) else {}
    merged = {**data, **{key: value for key, value in given.items() if value not in (None, "", [])}}
    origins = {
        field: ("explicit" if given.get(field) not in (None, "", []) else "inferred")
        for field in BRIEF_FIELDS
    }
    tone = _text(merged.get("tone"), 20)
    ratio = _text(merged.get("aspect_ratio"), 8)
    normalized = {
        "topic": _text(merged.get("topic"), 200),
        "audience": _text(merged.get("audience"), 200),
        "target_duration": _duration(merged.get("target_duration")),
        "focus_points": _text_list(
            merged.get("focus_points"), limit=MAX_FOCUS_POINTS, item_limit=120
        ),
        "tone": tone if tone in TONES else TONES[0],
        "aspect_ratio": ratio if ratio in ASPECT_SIZES else DEFAULT_ASPECT_RATIO,
    }
    return normalized, origins


def normalize_source(kind: object, content: object) -> tuple[str | None, str | None]:
    """原始输入：类型不合法或内容为空时视为没有原始输入。"""
    if kind not in INPUT_KINDS or not isinstance(content, str):
        return None, None
    trimmed = content.strip()[:MAX_SOURCE_CHARS]
    return (str(kind), trimmed) if trimmed else (None, None)


def source_excerpt(kind: str | None, content: str | None, *, limit: int = 6000) -> str | None:
    """交给提示词的原始输入：太长时截断并注明，避免把整篇文档塞给模型。"""
    if not content:
        return None
    if len(content) <= limit:
        return content
    return f"{content[:limit]}\n\n（原文共 {len(content)} 字，这里只截取前 {limit} 字）"


def guess_aspect_ratio(text: str) -> str:
    """从输入里找输出比例的说法；没有说时取默认画幅（竖屏）。"""
    if re.search(r"16\s*[:：]\s*9|横屏|横版", text):
        return "16:9"
    return DEFAULT_ASPECT_RATIO
