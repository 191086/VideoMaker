"""导出装配配音的回归：read_shot_audio 的本地缓存必须跟着 audio_key 走。

曾经的 bug：缓存只按 {shot_id}.mp3 的存在性判断——先静音导出、后配音再导出会装进
静音文件；改配音后导出装进旧音频。文件名带 audio_key 哈希 + 大小核对是这里的契约。
"""

from pathlib import Path

import pytest

from app.models import Shot
from app.services import projects as svc
from app.services import render as render_service


async def test_read_shot_audio_fetches_by_audio_key(tmp_path: Path) -> None:
    storage = svc.get_storage()
    storage.put_bytes("tts/s1/a.mp3", b"A" * 32)
    shot = Shot(id="s1", audio_key="tts/s1/a.mp3")

    first = await svc.read_shot_audio(shot, tmp_path)
    assert first.read_bytes() == b"A" * 32

    # 同一 audio_key 再读复用缓存文件（不重复下载）。
    again = await svc.read_shot_audio(shot, tmp_path)
    assert again == first


async def test_read_shot_audio_after_retts_uses_new_audio(tmp_path: Path) -> None:
    """重新配音（新 audio_key）后导出必须装新音频，旧缓存文件不再被读到。"""
    storage = svc.get_storage()
    storage.put_bytes("tts/s1/old.mp3", b"OLD" * 10)
    storage.put_bytes("tts/s1/new.mp3", b"NEW" * 10)
    shot = Shot(id="s1", audio_key="tts/s1/old.mp3")
    stale = await svc.read_shot_audio(shot, tmp_path)

    shot.audio_key = "tts/s1/new.mp3"
    fresh = await svc.read_shot_audio(shot, tmp_path)
    assert fresh.name != stale.name
    assert fresh.read_bytes() == b"NEW" * 10


async def test_read_shot_audio_rewrites_corrupt_cache(tmp_path: Path) -> None:
    """本地缓存残缺（大小与对象不符）时按对象重新落盘，不沿用坏文件。"""
    storage = svc.get_storage()
    storage.put_bytes("tts/s1/a.mp3", b"A" * 32)
    shot = Shot(id="s1", audio_key="tts/s1/a.mp3")

    target = await svc.read_shot_audio(shot, tmp_path)
    target.write_bytes(b"BAD")

    repaired = await svc.read_shot_audio(shot, tmp_path)
    assert repaired.read_bytes() == b"A" * 32


async def test_read_shot_audio_requires_audio(tmp_path: Path) -> None:
    shot = Shot(id="s2")
    with pytest.raises(ValueError, match="配音"):
        await svc.read_shot_audio(shot, tmp_path)


def test_silence_cache_name_is_distinct_from_audio_cache() -> None:
    """静音文件不能占用配音缓存的名字（export 里按 {id}-silence-{时长} 命名）。"""
    shot = Shot(id="s1", audio_key="tts/s1/a.mp3")
    audio_name = svc.shot_audio_cache_name(shot)
    silence_name = f"{shot.id}-silence-{8.0:.2f}.mp3"
    assert audio_name != silence_name
    assert shot.id in audio_name and shot.id in silence_name


def test_cleanup_tmp_keeps_recent_files(monkeypatch, tmp_path: Path) -> None:
    """cleanup_tmp 只删超过 max_age 的陈旧文件：并发导出的新缓存不受影响。"""
    import os
    import time

    renders_dir = tmp_path / "renders"
    tmp = renders_dir / "tmp" / "audio"
    tmp.mkdir(parents=True)
    fresh = tmp / "fresh.mp3"
    stale = tmp / "stale.mp3"
    fresh.write_bytes(b"new")
    stale.write_bytes(b"old")
    old_time = time.time() - 48 * 3600
    os.utime(stale, (old_time, old_time))

    from app.core.config import get_settings as real_get_settings

    isolated = real_get_settings().model_copy(update={"renders_dir": str(renders_dir)})
    monkeypatch.setattr(render_service, "get_settings", lambda: isolated)

    render_service.cleanup_tmp(max_age_hours=24)

    assert fresh.exists()
    assert not stale.exists()
