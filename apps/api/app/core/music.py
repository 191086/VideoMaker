"""背景音乐（PRD §5.7.3）：项目级 BGM 的参数规范化与混音计划（纯逻辑，无 I/O）。

BGM 是项目级的一条音频素材（复用素材存储，Project.music 存它的对象 key）：整片循环铺底，
配音自动压过它——成片在拼接完成后的独立混音步（render.mix_music）里用 FFmpeg 合成；
预览端按同一组参数在播放器里叠加（音量包络公式与 afade 一致，见 web 的 lib/music.ts）。
"""

from __future__ import annotations

import math
from dataclasses import dataclass

# 音量 / 淡入淡出 / 裁剪的取值范围。
MIN_VOLUME, MAX_VOLUME = 0.0, 1.0
MAX_FADE = 10.0

DEFAULT_VOLUME = 0.5


def normalize_music(music: dict | None) -> dict:
    """清洗背景音乐设置：钳制范围、去掉缺省值（存储形态稳定，历史数据不会多出键）。"""
    data = music if isinstance(music, dict) else {}
    key = str(data.get("key") or "").strip()
    if not key:
        return {}

    def number(value, low: float, high: float, default: float) -> float:
        try:
            return round(min(high, max(low, float(value))), 3)
        except (TypeError, ValueError):
            return default

    volume = number(data.get("volume"), MIN_VOLUME, MAX_VOLUME, DEFAULT_VOLUME)
    fade_in = number(data.get("fadeIn"), 0, MAX_FADE, 0)
    fade_out = number(data.get("fadeOut"), 0, MAX_FADE, 0)
    trim_start = number(data.get("trimStart"), 0, 3600, 0)
    trim_end = data.get("trimEnd")
    trim_end = number(trim_end, trim_start, 3600, 0) if trim_end is not None else None
    result: dict = {"key": key, "volume": volume, "fadeIn": fade_in, "fadeOut": fade_out}
    if trim_start:
        result["trimStart"] = trim_start
    if trim_end is not None:
        result["trimEnd"] = trim_end
    result["loop"] = bool(data.get("loop", True))
    return result


@dataclass(frozen=True)
class MusicMixPlan:
    """一次背景音乐混音的实际参数（给 FFmpeg 与预览端共用同一组数值）。

    trimStart / trimEnd 是 BGM 的裁剪段（秒）；loopSegments 是裁剪段要循环的次数
    （0 = 不重复）；fadeOutStart / fadeOutDuration 是淡出的起点与时长。
    """

    trim_start: float
    """裁剪段的起点；None 的 trim_end 表示不设终点（裁到素材末尾）。"""
    trim_end: float | None
    loop_segments: int
    segment: float
    """裁剪段长度（秒）：mix_music 先裁出这一段，再对它做 -stream_loop 循环。"""
    volume: float
    fade_in_duration: float
    fade_out_start: float
    fade_out_duration: float


def mix_plan(
    music: dict | None,
    *,
    total: float,
    source_duration: float,
) -> MusicMixPlan | None:
    """计算把 BGM 混进总长 total 的成片所需的参数。

    - 裁剪段 [trimStart, trimEnd]（trimEnd 缺省到素材时长）；空段视为没有 BGM。
    - loop：BGM 段比片长短时循环铺满；不循环则 BGM 在段尾自然结束（amix duration=first
      以成片为准，BGM 提前结束就是提前结束）。
    - 淡入从段首开始；淡出对齐成片结尾。淡入淡出重叠时各砍一半，且都不超过片长的一半。
    """
    data = normalize_music(music)
    if not data or total <= 0:
        return None
    trim_start = float(data.get("trimStart", 0) or 0)
    trim_end = data.get("trimEnd")
    trim_end = float(trim_end) if trim_end is not None else None
    if trim_end is not None:
        # 终点超出素材时长时钳回素材末尾：段长按实际素材算，循环次数才铺得满
        # （source_duration 未知（0）时不钳，交给素材末尾的自然长度）。
        if source_duration > 0:
            trim_end = min(trim_end, source_duration)
        if trim_end <= trim_start:
            # 终点被裁到起点之前：钳到最短 0.5 秒的段，而不是报错。
            trim_end = (
                min(source_duration, trim_start + 0.5) if source_duration > 0 else trim_start + 0.5
            )
    segment = (trim_end if trim_end is not None else source_duration) - trim_start
    if segment <= 0:
        return None

    loop_segments = 0
    if data.get("loop", True) and segment < total:
        # 循环次数按裁剪段铺满片长计算（FFmpeg 的 stream_loop 次数）。
        loop_segments = max(0, math.ceil(total / segment) - 1)
    if not data.get("loop", True) and total > segment:
        # 不循环：淡出/淡入仍按片长算，但 BGM 只播一段。
        loop_segments = 0

    volume = float(data.get("volume", DEFAULT_VOLUME))
    fade_in = min(float(data.get("fadeIn", 0) or 0), total / 2)
    fade_out = min(float(data.get("fadeOut", 0) or 0), total / 2)
    if fade_in + fade_out > total:
        half = total / 2
        fade_in, fade_out = min(fade_in, half), min(fade_out, half)
    return MusicMixPlan(
        trim_start=trim_start,
        trim_end=trim_end,
        loop_segments=loop_segments,
        segment=segment,
        volume=volume,
        fade_in_duration=fade_in,
        fade_out_start=max(0.0, total - fade_out),
        fade_out_duration=fade_out,
    )


def trim_filter(plan: MusicMixPlan) -> str:
    """裁剪段的 FFmpeg 滤镜（空字符串 = 不裁剪，整段素材直接用）。

    裁剪发生在循环之前（mix_music 先把 [trimStart, trimEnd] 落成临时段文件，再对
    这一段 -stream_loop）：-stream_loop 在输入端先复制、后 atrim 会把全局时间戳
    [trimStart, trimEnd] 裁进循环拼接里，循环段不从 trimStart 起、end 语义也错。
    """
    if plan.trim_start <= 0 and plan.trim_end is None:
        return ""
    end = f":end={plan.trim_end:.3f}" if plan.trim_end is not None else ""
    return f"atrim=start={plan.trim_start:.3f}{end},asetpts=PTS-STARTPTS"


def afade_filter(plan: MusicMixPlan) -> str:
    """BGM 音频链的包络滤镜：音量 → 淡入 → 淡出（作用在裁剪段循环后的完整时间线上）。"""
    parts = [f"volume={plan.volume:.3f}"]
    if plan.fade_in_duration > 0:
        parts.append(f"afade=t=in:st=0.000:d={plan.fade_in_duration:.3f}")
    if plan.fade_out_duration > 0:
        parts.append(f"afade=t=out:st={plan.fade_out_start:.3f}:d={plan.fade_out_duration:.3f}")
    return ",".join(parts)
