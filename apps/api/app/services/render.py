"""视频合成：调用 Remotion CLI 渲染单个分镜，FFmpeg 拼接成片。"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import threading
import uuid
from pathlib import Path

from app.core.config import get_settings

RENDER_PIPELINE_VERSION = "2"

_BUNDLE_LOCK = threading.Lock()
_BUNDLE_PATH: Path | None = None
_BUNDLE_FINGERPRINT: str | None = None


class RenderError(Exception):
    pass


def _bundle_fingerprint() -> str:
    """渲染入口依赖的源码指纹；源码变化时重新 bundle。"""
    settings = get_settings()
    render_src = Path(settings.render_app_dir) / "src"
    repo_root = Path(settings.render_app_dir).parent.parent
    roots = [
        render_src,
        repo_root / "packages" / "animation" / "src",
        repo_root / "packages" / "scene-dsl" / "src",
    ]
    digest = hashlib.sha256()
    for root in roots:
        for file in sorted(root.rglob("*")):
            if file.is_file() and file.suffix in {".ts", ".tsx", ".css", ".json"}:
                digest.update(str(file.relative_to(root)).encode())
                digest.update(file.read_bytes())
    digest.update(RENDER_PIPELINE_VERSION.encode())
    return digest.hexdigest()[:16]


def ensure_bundle() -> Path:
    """预构建 Remotion bundle 并在进程内复用，避免每个分镜重复 webpack。"""
    global _BUNDLE_PATH, _BUNDLE_FINGERPRINT
    fingerprint = _bundle_fingerprint()
    with _BUNDLE_LOCK:
        if _BUNDLE_PATH and _BUNDLE_FINGERPRINT == fingerprint and _BUNDLE_PATH.exists():
            return _BUNDLE_PATH
        settings = get_settings()
        target = renders_root() / "bundle" / fingerprint
        if not target.exists():
            tmp = target.with_name(f"{target.name}.tmp-{uuid.uuid4().hex[:8]}")
            tmp.parent.mkdir(parents=True, exist_ok=True)
            result = subprocess.run(
                [
                    settings.pnpm_bin,
                    "exec",
                    "remotion",
                    "bundle",
                    "src/index.ts",
                    f"--out-dir={tmp}",
                    "--log=error",
                ],
                cwd=settings.render_app_dir,
                capture_output=True,
                text=True,
                timeout=settings.render_timeout,
            )
            if result.returncode != 0 or not tmp.exists():
                shutil.rmtree(tmp, ignore_errors=True)
                tail = (result.stderr or result.stdout)[-1200:]
                raise RenderError(f"Remotion bundle 失败：\n{tail}")
            if target.exists():
                # 另一个进程已经构建完成，丢弃当前临时产物。
                shutil.rmtree(tmp, ignore_errors=True)
            else:
                tmp.rename(target)
        _BUNDLE_PATH = target
        _BUNDLE_FINGERPRINT = fingerprint
        return target


def renders_root() -> Path:
    path = Path(get_settings().renders_dir)
    path.mkdir(parents=True, exist_ok=True)
    return path


def shots_cache_dir() -> Path:
    path = renders_root() / "shots"
    path.mkdir(parents=True, exist_ok=True)
    return path


def audio_public_dir() -> Path:
    """Remotion 的 public/audio 目录；渲染时通过 staticFile 引用。"""
    path = Path(get_settings().render_app_dir) / "public" / "audio"
    path.mkdir(parents=True, exist_ok=True)
    return path


def install_audio_for_render(shot_id: str, audio_bytes: bytes) -> str:
    """把旁白音频放进 Remotion public 目录，返回相对 public 的路径。"""
    target = audio_public_dir() / f"{shot_id}.mp3"
    target.write_bytes(audio_bytes)
    return f"audio/{shot_id}.mp3"


def make_silence(duration: float, out_path: Path) -> Path:
    settings = get_settings()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [
            settings.ffmpeg_bin,
            "-y",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=24000:cl=mono",
            "-t",
            f"{duration:.3f}",
            "-q:a",
            "9",
            "-acodec",
            "libmp3lame",
            str(out_path),
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RenderError(f"生成静音音频失败：{result.stderr[-400:]}")
    return out_path


def render_scene(props: dict, out_path: Path) -> None:
    """渲染单个分镜为 MP4（含旁白音频与字幕）。props 会被写入临时 JSON 交给 Remotion CLI。"""
    settings = get_settings()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    bundle = ensure_bundle()
    props_file = renders_root() / "tmp" / f"{uuid.uuid4()}.json"
    props_file.parent.mkdir(parents=True, exist_ok=True)
    props_file.write_text(json.dumps(props, ensure_ascii=False), encoding="utf-8")

    command = [
        settings.pnpm_bin,
        "exec",
        "remotion",
        "render",
        str(bundle),
        "Scene",
        str(out_path.resolve()),
        f"--props={props_file.resolve()}",
        f"--concurrency={settings.render_concurrency}",
        "--log=error",
    ]
    try:
        result = subprocess.run(
            command,
            cwd=settings.render_app_dir,
            capture_output=True,
            text=True,
            timeout=settings.render_timeout,
        )
    except subprocess.TimeoutExpired as error:
        raise RenderError("Remotion 渲染超时") from error
    except FileNotFoundError as error:
        raise RenderError(f"找不到可执行文件：{command[0]}") from error
    finally:
        props_file.unlink(missing_ok=True)

    if result.returncode != 0 or not out_path.exists():
        tail = (result.stderr or result.stdout)[-1200:]
        raise RenderError(f"Remotion 渲染失败：\n{tail}")


def concat_videos(files: list[Path], out_path: Path) -> None:
    """用 FFmpeg concat 拼接分镜视频；流参数不一致时回退到重编码。"""
    settings = get_settings()
    if not files:
        raise RenderError("没有可拼接的视频片段")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    list_file = out_path.parent / f"{out_path.stem}.txt"
    lines = []
    for file in files:
        escaped = str(file.resolve()).replace("'", "'\\''")
        lines.append(f"file '{escaped}'")
    list_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    base = [
        settings.ffmpeg_bin,
        "-y",
        "-loglevel",
        "error",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(list_file),
    ]
    copy = subprocess.run(
        [*base, "-c", "copy", str(out_path)], capture_output=True, text=True, timeout=600
    )
    if copy.returncode == 0 and out_path.exists() and out_path.stat().st_size > 0:
        list_file.unlink(missing_ok=True)
        return

    reencode = subprocess.run(
        [
            *base,
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-movflags",
            "+faststart",
            str(out_path),
        ],
        capture_output=True,
        text=True,
        timeout=1800,
    )
    list_file.unlink(missing_ok=True)
    if reencode.returncode != 0:
        raise RenderError(f"FFmpeg 拼接失败：\n{reencode.stderr[-800:]}")


def probe_video(path: Path) -> dict:
    settings = get_settings()
    result = subprocess.run(
        [
            settings.ffprobe_bin,
            "-v",
            "error",
            "-show_entries",
            "format=duration,size:stream=codec_type,codec_name,width,height,nb_frames",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    return json.loads(result.stdout)


def cleanup_tmp() -> None:
    tmp = renders_root() / "tmp"
    if tmp.exists():
        shutil.rmtree(tmp, ignore_errors=True)
