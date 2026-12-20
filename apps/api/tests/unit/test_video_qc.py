"""成片质量检测（PRD 第三阶段）的纯逻辑：ffmpeg 输出解析与问题判定。"""

from app.core.video_qc import (
    parse_blackdetect,
    parse_silencedetect,
    summarize_qc,
)

PROBE_OK = {
    "format": {"duration": "60.4"},
    "streams": [
        {"codec_type": "video", "codec_name": "h264", "width": 1080, "height": 1920},
        {"codec_type": "audio", "codec_name": "aac"},
    ],
}


def test_parse_blackdetect_lines() -> None:
    lines = [
        "[blackdetect @ 0x0] black_start:2.0 black_end:3.4 black_duration:1.4",
        "frame= 100 fps=30 q=-1.0 size=2048",
        "[blackdetect @ 0x0] black_start:10 black_end:10.9 black_duration:0.9",
    ]
    assert parse_blackdetect(lines) == [(2.0, 3.4), (10.0, 10.9)]
    assert parse_blackdetect([]) == []


def test_parse_silencedetect_pairs_start_and_end() -> None:
    lines = [
        "[silencedetect @ 0x0] silence_start: 1.2",
        "[silencedetect @ 0x0] silence_end: 2.4 | silence_duration: 1.2",
        "[silencedetect @ 0x0] silence_start: 8",
    ]
    # 没有结束标记的段丢弃（截断的音频）。
    assert parse_silencedetect(lines) == [(1.2, 2.4)]


def test_healthy_video_has_no_problems() -> None:
    result = summarize_qc(probe=PROBE_OK, black_runs=[], silence_runs=[])
    assert result["problems"] == []
    assert result["stats"]["duration"] == 60.4
    assert result["stats"]["width"] == 1080


def test_short_black_runs_are_ignored_but_long_ones_warn() -> None:
    """短黑段是转场淡入淡出的正常现象；超过阈值的才提示。"""
    ok = summarize_qc(probe=PROBE_OK, black_runs=[(5.0, 5.6)], silence_runs=[])
    assert ok["problems"] == []
    warned = summarize_qc(probe=PROBE_OK, black_runs=[(5.0, 7.4)], silence_runs=[])
    (problem,) = warned["problems"]
    assert problem["code"] == "black_frames" and problem["level"] == "warning"


def test_silence_and_missing_streams_are_reported() -> None:
    result = summarize_qc(
        probe=PROBE_OK,
        black_runs=[],
        silence_runs=[(0.0, 6.0), (20.0, 25.0)],
    )
    (problem,) = result["problems"]
    assert problem["code"] == "silence"
    assert len(problem["runs"]) == 2

    no_av = summarize_qc(probe={"format": {"duration": "0"}}, black_runs=[], silence_runs=[])
    codes = {p["code"] for p in no_av["problems"]}
    # 没有视频流时（无流即无画面）时长检查被跳过：no_video 已涵盖。
    assert {"no_video", "no_audio"} <= codes

    zero_len = summarize_qc(
        probe={
            "format": {"duration": "0"},
            "streams": [{"codec_type": "video", "codec_name": "h264"}],
        },
        black_runs=[],
        silence_runs=[],
    )
    assert any(p["code"] == "no_duration" for p in zero_len["problems"])
