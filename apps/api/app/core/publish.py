"""发布辅助（PRD §5.8.5）：平台发布规格检查与文案的极限词提醒（纯逻辑，无 I/O）。

平台规格以 PRD §5.8.1 与各平台公开要求为基准：竖屏 9:16（1080×1920）面向抖音 /
视频号 / 小红书，横屏 16:9（1920×1080）面向 Bilibili。系统不执行自动发布。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

MIN_BITRATE_MBPS = 4.0
RECOMMENDED_BITRATE_MBPS = 8.0


@dataclass(frozen=True)
class PlatformSpec:
    """目标平台的发布规格（时长 / 分辨率 / 画幅）。"""

    key: str
    label: str
    width: int
    height: int
    max_duration: float


# 平台 → 规格：抖音科普内容建议 60~180 秒（PRD §5.8.1）；Bilibili 是横屏。
PLATFORM_SPECS: dict[str, PlatformSpec] = {
    "auto": PlatformSpec("auto", "按比例推荐", 0, 0, 600),
    "douyin": PlatformSpec("douyin", "抖音", 1080, 1920, 600),
    "bilibili": PlatformSpec("bilibili", "哔哩哔哩", 1920, 1080, 3600),
    "wechat-channels": PlatformSpec("wechat-channels", "微信视频号", 1080, 1920, 3600),
}

# 常见平台极限词（广告法口径的子集）：出现在文案里时提醒用户自行斟酌，不做替换。
BANNED_WORDS = (
    "最好",
    "最佳",
    "最优",
    "最强",
    "第一",
    "国家级",
    "全网最低",
    "史上",
    "绝无仅有",
    "万能",
    "百分百",
    "100%",
    "必过",
    "稳赚",
)


def aspect_of(width: int, height: int) -> str:
    divisor = math_gcd(width, height) or 1
    return f"{width // divisor}:{height // divisor}"


def math_gcd(a: int, b: int) -> int:
    while b:
        a, b = b, a % b
    return a


def spec_check(
    *,
    platform: str,
    duration: float,
    width: int,
    height: int,
    bitrate_mbps: float | None,
) -> list[dict]:
    """按目标平台校验成片规格，返回问题清单（空 = 通过）。

    「按比例推荐」（auto）只查码率与时长上限，分辨率按画幅自适应不判。
    """
    spec = PLATFORM_SPECS.get(platform) or PLATFORM_SPECS["auto"]
    problems: list[dict] = []

    def add(code: str, message: str) -> None:
        problems.append({"code": code, "message": message})

    if duration <= 0:
        add("no_video", "还没有成功导出的成片")
        return problems
    if duration > spec.max_duration:
        add("too_long", f"时长 {duration:.0f} 秒超过{spec.label}的上限 {spec.max_duration:.0f} 秒")
    if spec.width > 0:
        if (width, height) != (spec.width, spec.height):
            add(
                "resolution",
                f"分辨率 {width}×{height} 不是{spec.label}的 {spec.width}×{spec.height}"
                f"（画幅 {aspect_of(width, height)}），要发这个平台请按它的画幅新建项目",
            )
    if bitrate_mbps is not None and bitrate_mbps < MIN_BITRATE_MBPS:
        add(
            "bitrate",
            f"码率约 {bitrate_mbps:.1f} Mbps，低于推荐的 {RECOMMENDED_BITRATE_MBPS:.0f} Mbps",
        )
    return problems


def banned_word_hits(text: str) -> list[str]:
    """文案里出现的极限词（PRD 要求避免平台违规词；只提醒不替换）。"""
    cleaned = re.sub(r"\s+", "", text)
    return [word for word in BANNED_WORDS if word in cleaned]
