"""配音 async 子进程辅助函数（probe_duration / apply_silence）的单测。

不依赖真实 ffmpeg / ffprobe：ffmpeg_bin / ffprobe_bin 指向临时目录里的桩脚本
（sys.executable 解释的 Python 脚本，kill 直接命中进程本身）。覆盖：输出解析、
非零退出、无法解析的时长、缺失二进制、超时 kill、取消 kill，以及 apply_silence
的滤镜链组装与 lead/tail 全 0 直通。这些函数此前从未被测试执行（探测只发生在
被假实现替换的环节里）。
"""

import asyncio
import os
import sys
from pathlib import Path

import pytest

from app.core.config import get_settings
from app.services import tts as tts_service
from app.services.tts import TTSError
from app.services.tts import apply_silence as real_apply_silence
from app.services.tts import probe_duration as real_probe_duration


@pytest.fixture(autouse=True)
def real_audio_pipeline(monkeypatch):
    """本文件测的是真的 async 子进程辅助函数：撤掉 conftest 的假探测 / 假补静默。"""
    monkeypatch.setattr(tts_service, "probe_duration", real_probe_duration)
    monkeypatch.setattr(tts_service, "apply_silence", real_apply_silence)


def _stub(directory: Path, name: str, body: str) -> str:
    path = directory / name
    path.write_text(f"#!{sys.executable}\n{body}")
    path.chmod(0o755)
    return str(path)


def _slow_stub(directory: Path, name: str, pid_file: Path, seconds: int = 30) -> str:
    """先写下自己的 pid 再长睡：超时 / 取消后按 pid 断言进程真的被 kill。"""
    return _stub(
        directory,
        name,
        "import os, time\n"
        f"open({str(pid_file)!r}, 'w').write(str(os.getpid()))\n"
        f"time.sleep({seconds})\n",
    )


def _assert_killed(pid_file: Path) -> None:
    pid = int(pid_file.read_text())
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


@pytest.fixture
def install_bins(monkeypatch, tmp_path: Path):
    """把 ffmpeg_bin / ffprobe_bin 换成指定桩脚本（tts 模块读的是自己的 get_settings）。"""

    def install(**bins: str) -> None:
        settings = get_settings().model_copy(update=bins)
        monkeypatch.setattr(tts_service, "get_settings", lambda: settings)

    return install


async def test_probe_duration_parses_ffprobe_output(install_bins, tmp_path: Path) -> None:
    install_bins(ffprobe_bin=_stub(tmp_path, "ffprobe", "print('3.5')\n"))

    assert await tts_service.probe_duration(tmp_path / "a.mp3") == 3.5


async def test_probe_duration_reports_failure_as_tts_error(install_bins, tmp_path: Path) -> None:
    install_bins(
        ffprobe_bin=_stub(
            tmp_path, "ffprobe", "import sys\nprint('boom', file=sys.stderr)\nraise SystemExit(3)\n"
        )
    )

    with pytest.raises(TTSError, match="读取音频时长失败"):
        await tts_service.probe_duration(tmp_path / "a.mp3")


async def test_probe_duration_rejects_unparsable_output(install_bins, tmp_path: Path) -> None:
    install_bins(ffprobe_bin=_stub(tmp_path, "ffprobe", "print('not-a-number')\n"))

    with pytest.raises(TTSError, match="无法解析的时长"):
        await tts_service.probe_duration(tmp_path / "a.mp3")


async def test_probe_duration_reports_missing_binary(install_bins, tmp_path: Path) -> None:
    install_bins(ffprobe_bin=str(tmp_path / "no-such-ffprobe"))

    with pytest.raises(TTSError, match="不可用"):
        await tts_service.probe_duration(tmp_path / "a.mp3")


async def test_probe_duration_timeout_kills_the_process(
    install_bins, tmp_path: Path, monkeypatch
) -> None:
    """探测超过 30 秒上限：kill 子进程并按 TTSError 处理（设计 §4 超时表）。"""
    pid_file = tmp_path / "probe.pid"
    install_bins(ffprobe_bin=_slow_stub(tmp_path, "ffprobe", pid_file))
    real_run = tts_service._run_process

    async def fast_timeout(*args, **kwargs):
        return await real_run(*args, **{**kwargs, "timeout": 1.5})

    monkeypatch.setattr(tts_service, "_run_process", fast_timeout)

    with pytest.raises(TTSError, match="读取音频时长超时"):
        await tts_service.probe_duration(tmp_path / "a.mp3")

    _assert_killed(pid_file)


async def test_probe_duration_cancel_kills_the_process(install_bins, tmp_path: Path) -> None:
    """取消（长任务的取消语义）：kill 子进程后原样上抛 CancelledError。"""
    pid_file = tmp_path / "probe.pid"
    install_bins(ffprobe_bin=_slow_stub(tmp_path, "ffprobe", pid_file))

    task = asyncio.ensure_future(tts_service.probe_duration(tmp_path / "a.mp3"))
    for _ in range(200):
        if pid_file.exists():
            break
        await asyncio.sleep(0.01)
    assert pid_file.exists(), "桩探测进程没有启动"

    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    _assert_killed(pid_file)


async def test_apply_silence_composes_the_filter_chain(install_bins, tmp_path: Path) -> None:
    """滤镜链组装（PRD §5.7.4）：lead 走 adelay（毫秒）、tail 走 apad；补完再探测时长。"""
    args_file = tmp_path / "ffmpeg-args.txt"
    install_bins(
        ffmpeg_bin=_stub(
            tmp_path,
            "ffmpeg",
            "import sys\n"
            f"open({str(args_file)!r}, 'w').write('\\n'.join(sys.argv[1:]))\n"
            "open(sys.argv[-1], 'wb').write(b'padded')\n",
        ),
        ffprobe_bin=_stub(tmp_path, "ffprobe", "print('7.7')\n"),
    )
    audio = tmp_path / "shot.mp3"
    audio.write_bytes(b"ID3raw")

    padded = await tts_service.apply_silence(audio, lead=0.8, tail=0.5, source_duration=4.2)

    assert padded == 7.7
    args = args_file.read_text()
    assert "-af" in args and "adelay=800,apad=pad_dur=0.500" in args
    assert not (tmp_path / "shot.padded.mp3").exists()  # 补完的文件替换回原路径


async def test_apply_silence_without_beats_is_a_pass_through(install_bins, tmp_path: Path) -> None:
    """lead/tail 全 0：直接返回原时长，不起 ffmpeg 子进程。"""
    args_file = tmp_path / "ffmpeg-args.txt"
    install_bins(
        ffmpeg_bin=_stub(
            tmp_path,
            "ffmpeg",
            f"open({str(args_file)!r}, 'w').write('should-not-run')\n",
        ),
    )
    audio = tmp_path / "shot.mp3"
    audio.write_bytes(b"ID3raw")

    assert await tts_service.apply_silence(audio, 0, 0, 4.2) == 4.2
    assert not args_file.exists()


async def test_apply_silence_timeout_kills_the_process(
    install_bins, tmp_path: Path, monkeypatch
) -> None:
    """补留白超过 60 秒上限：kill 子进程并按 TTSError 处理（设计 §4 超时表）。"""
    pid_file = tmp_path / "ffmpeg.pid"
    install_bins(ffmpeg_bin=_slow_stub(tmp_path, "ffmpeg", pid_file))
    real_run = tts_service._run_process

    async def fast_timeout(*args, **kwargs):
        return await real_run(*args, **{**kwargs, "timeout": 1.5})

    monkeypatch.setattr(tts_service, "_run_process", fast_timeout)
    audio = tmp_path / "shot.mp3"
    audio.write_bytes(b"ID3raw")

    with pytest.raises(TTSError, match="补叙事留白超时"):
        await tts_service.apply_silence(audio, 0.8, 0, 4.2)

    _assert_killed(pid_file)
