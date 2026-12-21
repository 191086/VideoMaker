"""成片质量检测（PRD §12 第三阶段·渲染与导出）：黑帧、静音与规格的判定纯逻辑。

ffmpeg 的 blackdetect / silencedetect 在真实导出后运行（`render.run_video_qc`），
这里只做与 ffmpeg 无关的两件事：解析它的行输出为时间段，以及把「探测结果 + 时长」
判成问题清单——单测不跑 ffmpeg 就能覆盖判定规则。检测是事后提示不是门禁：成片
已经生成，问题列出来供用户决定是否重导。
"""

from __future__ import annotations

import re

# 连续黑帧超过 1.5 秒算问题（转场淡入淡出只有 0.4~0.8 秒，不会误报）。
BLACK_RUN_LIMIT = 1.5
# 连续静音超过 4 秒算问题（叙事留白只有 0.8 秒，不会误报）。
SILENCE_RUN_LIMIT = 4.0


def parse_blackdetect(lines: list[str]) -> list[tuple[float, float]]:
    """blackdetect 的输出行 → [(开始, 结束)]（单位秒）。"""
    runs: list[tuple[float, float]] = []
    for line in lines:
        match = re.search(r"black_start:([\d.]+)\s+black_end:([\d.]+)", line)
        if match:
            runs.append((float(match.group(1)), float(match.group(2))))
    return runs


def parse_silencedetect(lines: list[str]) -> list[tuple[float, float]]:
    """silencedetect 的输出行 → [(开始, 结束)]。开始与结束分行出现。"""
    runs: list[tuple[float, float]] = []
    start: float | None = None
    for line in lines:
        start_match = re.search(r"silence_start:\s*([\d.-]+)", line)
        if start_match:
            start = float(start_match.group(1))
            continue
        end_match = re.search(r"silence_end:\s*([\d.]+)", line)
        if end_match and start is not None:
            runs.append((start, float(end_match.group(1))))
            start = None
    return runs


def _long_runs(runs: list[tuple[float, float]], limit: float) -> list[tuple[float, float]]:
    return [(start, end) for start, end in runs if end - start >= limit]


def summarize_qc(
    *,
    probe: dict,
    black_runs: list[tuple[float, float]],
    silence_runs: list[tuple[float, float]],
) -> dict:
    """探测结果 → 问题清单与统计。problems 为空 = 质量合格。"""
    problems: list[dict] = []
    streams = probe.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    duration = float((probe.get("format") or {}).get("duration") or 0.0)

    if video is None:
        problems.append({"level": "error", "code": "no_video", "message": "成片里没有视频流"})
    elif duration <= 0:
        problems.append({"level": "error", "code": "no_duration", "message": "成片时长为 0"})

    blacks = _long_runs(black_runs, BLACK_RUN_LIMIT)
    if blacks:
        total_black = sum(end - start for start, end in blacks)
        ratio = total_black / duration if duration > 0 else 0.0
        problems.append(
            {
                "level": "warning",
                "code": "black_frames",
                "message": (
                    f"检测到 {len(blacks)} 段共 {total_black:.1f} 秒黑帧"
                    f"（占全片 {ratio:.0%}），可能是渲染失败或淡出过长"
                ),
                "runs": [{"start": round(s, 2), "end": round(e, 2)} for s, e in blacks],
            }
        )

    silences = _long_runs(silence_runs, SILENCE_RUN_LIMIT)
    if audio is None:
        problems.append({"level": "warning", "code": "no_audio", "message": "成片里没有音频轨"})
    elif silences:
        total_silence = sum(end - start for start, end in silences)
        problems.append(
            {
                "level": "warning",
                "code": "silence",
                "message": (
                    f"检测到 {len(silences)} 段共 {total_silence:.1f} 秒静音，"
                    "旁白可能缺失或没有配音"
                ),
                "runs": [{"start": round(s, 2), "end": round(e, 2)} for s, e in silences],
            }
        )

    stats = {
        "duration": round(duration, 2),
        "video": (video or {}).get("codec_name"),
        "audio": (audio or {}).get("codec_name"),
        "width": (video or {}).get("width"),
        "height": (video or {}).get("height"),
        "black_runs": len(black_runs),
        "silence_runs": len(silence_runs),
    }
    return {"problems": problems, "stats": stats}
