"""项目封面：从成片里抽一帧（FFmpeg 命令行编排，不真正运行 FFmpeg）。"""

from types import SimpleNamespace

import pytest

import app.services.render as render_service
from app.services.render import RenderError


@pytest.fixture
def ffmpeg(monkeypatch, tmp_path):
    calls = []

    def fake_run(command, **kwargs):
        calls.append((command, kwargs))
        # 模拟 ffmpeg：成功时写出图片，失败时什么都不写。
        if fake_run.ok:
            from pathlib import Path

            Path(command[-1]).write_bytes(b"jpeg")
        return SimpleNamespace(
            returncode=0 if fake_run.ok else 1, stderr="boom" if not fake_run.ok else ""
        )

    fake_run.ok = True
    monkeypatch.setattr(render_service.subprocess, "run", fake_run)
    monkeypatch.setattr(
        render_service, "get_settings", lambda: SimpleNamespace(ffmpeg_bin="ffmpeg")
    )
    return calls


def test_extract_cover_scales_a_single_frame_to_a_card_image(ffmpeg, tmp_path) -> None:
    out = tmp_path / "covers" / "cover.jpg"

    path = render_service.extract_cover(tmp_path / "final.mp4", out, at=1.5, width=540)

    assert path == out and out.read_bytes() == b"jpeg"
    command, kwargs = ffmpeg[0]
    assert command[:2] == ["ffmpeg", "-y"]
    # 取指定时间点的一帧，按宽度等比缩放，输出 JPEG。
    assert command[command.index("-ss") + 1] == "1.500"
    assert command[command.index("-i") + 1] == str(tmp_path / "final.mp4")
    assert command[command.index("-frames:v") + 1] == "1"
    assert command[command.index("-vf") + 1] == "scale=540:-2"
    assert command[-1] == str(out)
    assert kwargs["timeout"] > 0


def test_extract_cover_rejects_a_negative_timestamp(ffmpeg, tmp_path) -> None:
    render_service.extract_cover(tmp_path / "final.mp4", tmp_path / "cover.jpg", at=-3)
    command, _ = ffmpeg[0]
    assert command[command.index("-ss") + 1] == "0.000"


def test_extract_cover_raises_when_ffmpeg_produces_nothing(ffmpeg, tmp_path) -> None:
    ffmpeg[0] if ffmpeg else None
    run = render_service.subprocess.run
    run.ok = False
    with pytest.raises(RenderError, match="boom"):
        render_service.extract_cover(tmp_path / "final.mp4", tmp_path / "cover.jpg")
