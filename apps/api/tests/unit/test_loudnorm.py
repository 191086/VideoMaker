"""统一响度（M9）：两遍 loudnorm 的纯逻辑 + 真实 ffmpeg 的端到端回归。

端到端测试跑真实 ffmpeg 二进制（审查二轮的要求：不许 mock 被测路径）——生成 6 秒
合成视频，跑测量 + 线性应用两遍，断言输出采样率 48kHz、响度 ≈ -16 LUFS。上一轮
的纯逻辑断言把错误选项名（measured_threshold/target_offset）也断言了进去，掩盖了
真实路径全断：ffmpeg 7.1 的滤镜参数是 measured_thresh / offset。
"""

import shutil
import subprocess

import pytest

from app.core.config import get_settings
from app.services.render import (
    LOUDNORM_SAMPLE_RATE,
    build_loudnorm_command,
    loudnorm_filter,
    measure_loudness,
    parse_loudnorm_measurements,
)

_MEASURE_LOG = (
    "[Parsed_loudnorm_0 @ 0x7f8] loudnorm: parsed output:\n"
    "{\n"
    '\t"input_i" : "-18.53",\n'
    '\t"input_tp" : "-2.14",\n'
    '\t"input_lra" : "8.20",\n'
    '\t"input_thresh" : "-28.71",\n'
    '\t"output_i" : "-16.05",\n'
    '\t"output_tp" : "-1.51",\n'
    '\t"output_lra" : "7.50",\n'
    '\t"output_thresh" : "-26.20",\n'
    '\t"normalization_type" : "dynamic",\n'
    '\t"target_offset" : "0.12"\n'
    "}\n"
    "size=N/A time=00:00:08.00 bitrate=N/A speed=12.3x\n"
)


def test_parse_loudnorm_measurements_reads_the_json_blob() -> None:
    measurements = parse_loudnorm_measurements(_MEASURE_LOG)
    assert measurements == {
        "measured_I": "-18.53",
        "measured_TP": "-2.14",
        "measured_LRA": "8.20",
        "measured_thresh": "-28.71",
        "offset": "0.12",
    }


def test_loudnorm_filter_uses_linear_mode_with_measurements() -> None:
    measurements = parse_loudnorm_measurements(_MEASURE_LOG)
    line = loudnorm_filter(measurements)
    assert line.startswith("loudnorm=I=-16:TP=-1.5:LRA=11:linear=true:")
    assert "measured_I=-18.53" in line
    # ffmpeg 滤镜参数名（回归：measured_threshold / target_offset 不存在，第二遍必失败）。
    assert "measured_thresh=-28.71" in line
    assert "offset=0.12" in line
    assert "measured_threshold" not in line
    assert "target_offset" not in line

    # 没有测量参数（第一遍失败等）退回动态单通。
    assert loudnorm_filter(None) == "loudnorm=I=-16:TP=-1.5:LRA=11"


def test_build_loudnorm_command_forces_48k_output() -> None:
    """第二遍命令必须带 -ar 48000：动态模式的 192kHz 重采样不允许带进成片。"""
    from pathlib import Path

    measurements = parse_loudnorm_measurements(_MEASURE_LOG)
    command = build_loudnorm_command("ffmpeg", Path("v.mp4"), Path("o.mp4"), measurements)
    assert "-ar" in command
    assert command[command.index("-ar") + 1] == str(LOUDNORM_SAMPLE_RATE)
    assert command[command.index("-af") + 1] == loudnorm_filter(measurements)
    assert "-c:v" in command and command[command.index("-c:v") + 1] == "copy"


def _ffmpeg_available() -> bool:
    return (
        shutil.which(get_settings().ffmpeg_bin) is not None
        and shutil.which(get_settings().ffprobe_bin) is not None
    )


@pytest.mark.skipif(not _ffmpeg_available(), reason="本机没有 ffmpeg / ffprobe")
def test_normalize_loudness_two_pass_on_real_ffmpeg(tmp_path) -> None:
    """真实 ffmpeg 端到端：6s 合成视频 → 测量 → 线性应用 → 48kHz 且 ≈ -16 LUFS。"""
    from pathlib import Path

    settings = get_settings()
    video = tmp_path / "quiet.mp4"
    subprocess.run(
        [
            settings.ffmpeg_bin,
            "-y",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=6",
            "-f",
            "lavfi",
            "-i",
            "testsrc=duration=6:size=320x240:rate=15",
            "-shortest",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(video),
        ],
        check=True,
        capture_output=True,
        timeout=120,
    )

    measurements = measure_loudness(Path(video))
    assert measurements is not None, "真实 ffmpeg 的测量输出必须能解析出实测参数"
    normalized = tmp_path / "loud.mp4"
    result = subprocess.run(
        build_loudnorm_command(settings.ffmpeg_bin, Path(video), normalized, measurements),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr[-800:]

    # 输出采样率统一 48kHz（-ar 生效；动态模式的 192kHz 不允许带进成片）。
    probe = subprocess.run(
        [
            settings.ffprobe_bin,
            "-v",
            "error",
            "-select_streams",
            "a:0",
            "-show_entries",
            "stream=sample_rate",
            "-of",
            "csv=p=0",
            str(normalized),
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    assert probe.stdout.strip() == str(LOUDNORM_SAMPLE_RATE)

    # 输出响度落在目标上（linear 两遍的精度）：|LUFS + 16| < 0.5。
    output_measure = measure_loudness(Path(normalized))
    assert output_measure is not None
    assert abs(float(output_measure["measured_I"]) + 16) < 0.5
