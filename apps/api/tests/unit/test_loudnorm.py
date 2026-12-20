"""统一响度（审查 M9 回归）：两遍 loudnorm 的测量解析、滤镜与命令构造（纯逻辑，不跑 ffmpeg）。

真实 ffmpeg 的两遍归一（输出 LUFS ≈ -16）由真实导出的人工验收覆盖。
"""

import json

from app.services.render import (
    LOUDNORM_SAMPLE_RATE,
    build_loudnorm_command,
    loudnorm_filter,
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
        "measured_threshold": "-28.71",
        "target_offset": "0.12",
    }


def test_parse_loudnorm_measurements_returns_none_on_garbage() -> None:
    assert parse_loudnorm_measurements("no json here") is None
    assert parse_loudnorm_measurements('{"input_i": -1}') is None  # 缺字段
    assert parse_loudnorm_measurements("{broken") is None


def test_loudnorm_filter_uses_linear_mode_with_measurements() -> None:
    measurements = parse_loudnorm_measurements(_MEASURE_LOG)
    line = loudnorm_filter(measurements)
    assert line.startswith("loudnorm=I=-16:TP=-1.5:LRA=11:linear=true:")
    assert "measured_I=-18.53" in line
    assert "measured_threshold=-28.71" in line
    assert "target_offset=0.12" in line

    # 没有测量参数（第一遍失败等）退回动态单通。
    assert loudnorm_filter(None) == "loudnorm=I=-16:TP=-1.5:LRA=11"


def test_build_loudnorm_command_forces_48k_output() -> None:
    """第二遍命令必须带 -ar 48000：动态模式的 192kHz 重采样不允许带进成片。"""
    measurements = parse_loudnorm_measurements(_MEASURE_LOG)
    command = build_loudnorm_command(
        "ffmpeg",
        __import__("pathlib").Path("v.mp4"),
        __import__("pathlib").Path("o.mp4"),
        measurements,
    )
    assert "-ar" in command
    assert command[command.index("-ar") + 1] == str(LOUDNORM_SAMPLE_RATE)
    assert command[command.index("-af") + 1] == loudnorm_filter(measurements)
    assert "-c:v" in command and command[command.index("-c:v") + 1] == "copy"


def test_measurement_json_is_valid_against_real_shape() -> None:
    """解析器的输入假设与 ffmpeg 实际输出形状一致（字段名 / 字符串数值）。"""
    data = json.loads(_MEASURE_LOG[_MEASURE_LOG.index("{") : _MEASURE_LOG.rindex("}") + 1])
    assert data["normalization_type"] == "dynamic"
    assert isinstance(data["input_i"], str)
