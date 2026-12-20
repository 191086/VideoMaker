"""视频合成：调用 Remotion CLI 渲染单个分镜，FFmpeg 拼接成片。"""

from __future__ import annotations

import hashlib
import json
import math
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path

from app.core.config import get_settings
from app.core.media import media_file_name, media_refs
from app.core.music import MusicMixPlan, afade_filter, trim_filter
from app.core.transitions import Transition, transition_filter_graph
from app.core.video_qc import parse_blackdetect, parse_silencedetect, summarize_qc
from app.services.storage import get_storage

RENDER_PIPELINE_VERSION = "2"
# 与 apps/render/src/SceneComposition.tsx 的 FPS 保持一致。
RENDER_FPS = 30
# 单帧渲染远快于整段视频，卡住时不应让同步的评审请求等到 render_timeout。
STILL_TIMEOUT = 120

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
        # 设计令牌被 scene-dsl/src/tokens.ts 直接 import，bundle 会把它烙进去：
        # 只改令牌 JSON 也必须让指纹失效，否则导出会继续用旧 bundle，与 web 预览不一致。
        repo_root / "packages" / "scene-dsl" / "tokens",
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


def media_public_dir() -> Path:
    """Remotion 的 public/media 目录：场景引用的媒体库对象渲染前放到这里，经 staticFile 引用。"""
    path = Path(get_settings().render_app_dir) / "public" / "media"
    path.mkdir(parents=True, exist_ok=True)
    return path


def install_media_for_render(scene: dict) -> list[str]:
    """把场景里 image / video 引用的媒体库对象放进 Remotion public 目录，返回落成的文件名。

    场景里的 `media://key` 原样保留：Remotion 侧按同一条规则（mediaFileName）把 key 落成
    `media/<文件名>` 再经 staticFile 引用，所以这里只需要保证文件在那个位置。
    """
    storage = get_storage()
    installed: list[str] = []
    for key in media_refs(scene):
        name = media_file_name(key)
        target = media_public_dir() / name
        # 已有的同名文件要核对大小：对象的 key 不可变，但本地这一份可能不完整（写入被打断、
        # 或被别的流程换成了占位内容）。只看「文件存在」会让坏文件一直留着，渲染时报
        # moov atom not found；对象大小一致才当作已经装好、不重复下载。
        if not target.exists() or target.stat().st_size != storage.stat(key).size:
            target.write_bytes(storage.get_bytes(key))
        installed.append(name)
    return installed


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


def sync_static_assets(bundle: Path, props: dict) -> list[str]:
    """把本次渲染用到的静态文件从源码的 public/ 同步到 bundle 的 public/，返回同步的相对路径。

    Remotion CLI 渲染预构建的 bundle 时，静态文件是从 bundle 自己的 public/ 起服务的——那是 bundle
    构建那一刻从源码 public/ 拷过去的快照。旁白音频与媒体库对象都是渲染前才安装进源码 public/ 的
    （见 install_audio_for_render / install_media_for_render），bundle 已经存在时它们不在快照里，
    渲染就会 404。所以在每次调用 Remotion 之前，把这次用到的文件补进 bundle。
    """
    settings = get_settings()
    source = Path(settings.render_app_dir) / "public"
    target = bundle / "public"
    names = [props["audioSrc"]] if isinstance(props.get("audioSrc"), str) else []
    names.extend(f"media/{media_file_name(key)}" for key in media_refs(props.get("scene") or {}))
    synced: list[str] = []
    for name in names:
        origin, destination = source / name, target / name
        # 已经在 bundle 里的也要核对：源文件可能更新过（重新配音、重新安装的媒体）。只看「存在」
        # 会让 bundle 一直用旧快照——旧配音、被截断的片段都这样进过成片。copy2 保留修改时间，
        # 所以按大小 + 修改时间判断有没有变化，没变的文件不必每次都重拷。
        changed = not destination.is_file() or not _same_file(origin, destination)
        if origin.is_file() and changed:
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(origin, destination)
            synced.append(name)
    return synced


def _same_file(origin: Path, destination: Path) -> bool:
    """两个文件的大小与修改时间都相同（copy2 之后的拷贝满足这个条件）。"""
    source_stat, target_stat = origin.stat(), destination.stat()
    return (
        source_stat.st_size == target_stat.st_size
        and source_stat.st_mtime_ns == target_stat.st_mtime_ns
    )


def _run_remotion(
    subcommand: str, extra: list[str], props: dict, out_path: Path, *, label: str, timeout: int
) -> None:
    """用预构建 bundle 调用 Remotion CLI；props 写入临时 JSON，失败时带上日志尾部。"""
    settings = get_settings()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    bundle = ensure_bundle()
    sync_static_assets(bundle, props)
    props_file = renders_root() / "tmp" / f"{uuid.uuid4()}.json"
    props_file.parent.mkdir(parents=True, exist_ok=True)
    props_file.write_text(json.dumps(props, ensure_ascii=False), encoding="utf-8")

    command = [
        settings.pnpm_bin,
        "exec",
        "remotion",
        subcommand,
        str(bundle),
        "Scene",
        str(out_path.resolve()),
        f"--props={props_file.resolve()}",
        *extra,
    ]
    try:
        result = subprocess.run(
            command,
            cwd=settings.render_app_dir,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as error:
        raise RenderError(f"{label}超时") from error
    except FileNotFoundError as error:
        raise RenderError(f"找不到可执行文件：{command[0]}") from error
    finally:
        props_file.unlink(missing_ok=True)

    if result.returncode != 0 or not out_path.exists():
        tail = (result.stderr or result.stdout)[-1200:]
        raise RenderError(f"{label}失败：\n{tail}")


def render_scene(props: dict, out_path: Path) -> None:
    """渲染单个分镜为 MP4（含旁白音频与字幕）。props 会被写入临时 JSON 交给 Remotion CLI。"""
    settings = get_settings()
    _run_remotion(
        "render",
        [f"--concurrency={settings.render_concurrency}", "--log=error"],
        props,
        out_path,
        label="Remotion 渲染",
        timeout=settings.render_timeout,
    )


def still_frame_count(scene: dict) -> int:
    """场景可渲染的总帧数，即 Remotion 合成的 durationInFrames（与 Root.tsx 的 ceil 算法一致）。"""
    duration = float((scene or {}).get("duration") or 0)
    return max(1, math.ceil(duration * RENDER_FPS))


def render_still(props: dict, out_path: Path, frame: int) -> None:
    """渲染分镜的指定帧为 PNG（半尺寸），供视觉评审使用。

    frame 会被钳制在 [0, durationInFrames - 1] 内：Remotion 对越界帧号直接报错。
    """
    frame = min(max(0, frame), still_frame_count(props.get("scene") or {}) - 1)
    _run_remotion(
        "still",
        [
            f"--frame={frame}",
            f"--scale={get_settings().refine_still_scale}",
            "--log=error",
            "--overwrite",
        ],
        props,
        out_path,
        label="Remotion 静帧渲染",
        timeout=STILL_TIMEOUT,
    )


def extract_cover(video_path: Path, out_path: Path, *, at: float = 0.0, width: int = 540) -> Path:
    """从成片里取一帧作为封面图（JPEG，按宽度等比缩放）。"""
    settings = get_settings()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [
            settings.ffmpeg_bin,
            "-y",
            "-loglevel",
            "error",
            "-ss",
            f"{max(0.0, at):.3f}",
            "-i",
            str(video_path),
            "-frames:v",
            "1",
            "-vf",
            f"scale={width}:-2",
            "-q:v",
            "3",
            str(out_path),
        ],
        capture_output=True,
        text=True,
        timeout=120,
    )
    if result.returncode != 0 or not out_path.exists():
        raise RenderError(f"提取封面失败：{result.stderr[-400:]}")
    return out_path


def concat_videos(
    files: list[Path],
    out_path: Path,
    *,
    lengths: list[float] | None = None,
    transitions: list[Transition] | None = None,
    size: tuple[int, int] | None = None,
) -> None:
    """拼接分镜视频。

    没有转场时用 concat demuxer 直接拼接（流参数一致时不重编码），失败再回退到重编码。
    有转场时改用 xfade / acrossfade 滤镜图合成（必须重编码）：转场只发生在拼接这一步，
    分镜片段本身不变，所以改一处转场不需要重渲任何一镜。lengths 是各片段的时长（秒），
    transitions 与之一一对应，size 是画布尺寸。
    """
    settings = get_settings()
    if not files:
        raise RenderError("没有可拼接的视频片段")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if transitions and any(transitions):
        _concat_with_transitions(files, out_path, lengths or [], transitions, size)
        return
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


def _concat_with_transitions(
    files: list[Path],
    out_path: Path,
    lengths: list[float],
    transitions: list[Transition],
    size: tuple[int, int] | None,
) -> None:
    """按 scene.transition 把分镜片段叠化拼接成成片（画面 xfade、声音 acrossfade，时长一致）。"""
    settings = get_settings()
    if size is None or len(lengths) != len(files) or len(transitions) != len(files):
        raise RenderError("拼接转场需要每个片段的时长与画布尺寸")
    graph, _ = transition_filter_graph(lengths, transitions, size=size, fps=RENDER_FPS)
    inputs: list[str] = []
    for file in files:
        inputs.extend(["-i", str(file)])
    result = subprocess.run(
        [
            settings.ffmpeg_bin,
            "-y",
            "-loglevel",
            "error",
            *inputs,
            "-filter_complex",
            graph,
            "-map",
            "[out_v]",
            "-map",
            "[out_a]",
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
            "-b:a",
            "160k",
            "-movflags",
            "+faststart",
            str(out_path),
        ],
        capture_output=True,
        text=True,
        timeout=1800,
    )
    if result.returncode != 0 or not out_path.exists() or out_path.stat().st_size == 0:
        raise RenderError(f"FFmpeg 转场拼接失败：\n{result.stderr[-800:]}")


def mix_music(video: Path, music_path: Path, plan: MusicMixPlan, out_path: Path) -> None:
    """把背景音乐混进拼接后的成片（PRD §5.7.3）。

    视频流直接 copy，只重编码音频：两路音频 amix（normalize=0 保持各自音量，配音不被
    压低），时长以成片为准。裁剪与循环分两步——先把 [trimStart, trimEnd] 落成临时段
    文件，再对这一段 -stream_loop；循环只能套在裁剪后的段上（滤镜由 core.music 生成，
    纯逻辑、可单测），反过来会在循环拼接的时间流上裁全局时间戳，段不成立于循环。
    """
    settings = get_settings()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    source = music_path
    segment_file = out_path.with_name(f"{out_path.stem}.bgm-segment.wav")
    trim = trim_filter(plan)
    if trim:
        extracted = subprocess.run(
            [
                settings.ffmpeg_bin,
                "-y",
                "-loglevel",
                "error",
                "-i",
                str(music_path.resolve()),
                "-af",
                trim,
                "-c:a",
                "pcm_s16le",
                str(segment_file.resolve()),
            ],
            capture_output=True,
            text=True,
            timeout=300,
        )
        if extracted.returncode != 0 or not segment_file.exists():
            raise RenderError(f"背景音乐裁剪失败：\n{extracted.stderr[-800:]}")
        source = segment_file
    try:
        command = [
            settings.ffmpeg_bin,
            "-y",
            "-loglevel",
            "error",
            "-i",
            str(video.resolve()),
        ]
        if plan.loop_segments > 0:
            command.extend(["-stream_loop", str(plan.loop_segments)])
        command.extend(["-i", str(source.resolve())])
        command.extend(
            [
                "-filter_complex",
                f"[1:a]{afade_filter(plan)}[bgm];[0:a][bgm]amix=inputs=2:duration=first:normalize=0[aout]",
                "-map",
                "0:v",
                "-map",
                "[aout]",
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-b:a",
                "160k",
                "-movflags",
                "+faststart",
                str(out_path.resolve()),
            ]
        )
        result = subprocess.run(command, capture_output=True, text=True, timeout=600)
        if result.returncode != 0 or not out_path.exists() or out_path.stat().st_size == 0:
            raise RenderError(f"背景音乐混音失败：\n{result.stderr[-800:]}")
    finally:
        if segment_file.exists():
            segment_file.unlink(missing_ok=True)


def probe_media_duration(path: Path) -> float:
    """媒体文件的时长（秒，音频 / 视频通用）；读不到时返回 0（由调用方决定回退）。"""
    settings = get_settings()
    result = subprocess.run(
        [
            settings.ffprobe_bin,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "csv=p=0",
            str(path),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    try:
        return float(result.stdout.strip())
    except ValueError:
        return 0.0


# 常见的 CJK 字体路径（macOS / Linux）：封面标题叠加需要真实字体文件，ffmpeg 的默认字体
# 不一定有中文字形。探测不到时标题叠加会报错（调用方决定降级为不加标题）。
_CJK_FONT_CANDIDATES = (
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
)


def find_cjk_font() -> Path | None:
    """探测一个可用的中文字体文件（封面标题叠加用）。"""
    settings = get_settings()
    configured = getattr(settings, "cover_font_path", None)
    for candidate in (configured, *(str(path) for path in _CJK_FONT_CANDIDATES)):
        if candidate and Path(candidate).is_file():
            return Path(candidate)
    return None


def overlay_cover_title(image_path: Path, title: str, out_path: Path) -> Path:
    """在封面图底部叠加标题文字（PRD §5.8.5）。

    drawtext 需要真实字体文件：探测不到中文字体时抛 RenderError（调用方降级为不加标题，
    不阻塞封面生成）。文字带半透明底衬条，放在画面下方约 6% 处。
    """
    settings = get_settings()
    font = find_cjk_font()
    if font is None or not title.strip():
        raise RenderError("没有可用的中文字体或标题为空，封面不加标题")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    # drawtext 的文本需要转义特殊字符（: 与 \ 是滤镜语法）；字体路径带空格时用单引号包住。
    safe = title.strip().replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")
    font_arg = str(font).replace("'", "\\'")
    command = [
        settings.ffmpeg_bin,
        "-y",
        "-loglevel",
        "error",
        "-i",
        str(image_path.resolve()),
        "-vf",
        (
            "drawbox=x=0:y=ih*0.82:w=iw:h=ih*0.18:color=black@0.55:t=fill,"
            f"drawtext=fontfile='{font_arg}':text='{safe}':fontcolor=white:fontsize=h/14:"
            "x=(w-text_w)/2:y=h*0.82+(h*0.18-text_h)/2"
        ),
        "-q:v",
        "3",
        str(out_path.resolve()),
    ]
    result = subprocess.run(command, capture_output=True, text=True, timeout=120)
    if result.returncode != 0 or not out_path.exists():
        raise RenderError(f"封面标题叠加失败：\n{result.stderr[-400:]}")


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


# 统一响度的目标（EBU R128，短视频平台标准）：目标响度 -16 LUFS、真峰值 -1.5 dBTP、
# 响度范围 11 LU。两遍归一化都用同一组目标参数。
LOUDNORM_TARGET = "I=-16:TP=-1.5:LRA=11"
# 成片音频统一 48kHz（响度归一在动态模式下会把采样率重采样到 192kHz）。
LOUDNORM_SAMPLE_RATE = 48000


def parse_loudnorm_measurements(output: str) -> dict | None:
    """解析单通 loudnorm 的 print_format=json 测量结果（混在 ffmpeg 日志输出里）。

    解析失败（找不到 JSON 或字段缺失）返回 None，由调用方退回动态单通模式。
    第二遍的选项名是 ffmpeg 滤镜参数名（`ffmpeg -h filter=loudnorm`）：
    measured_thresh / offset——JSON 里的字段叫 input_thresh / target_offset，
    两者不是同一个名字（审查二轮：写成 measured_threshold/target_offset 时
    loudnorm 直接参数报错，第二遍失败）。
    """
    start, end = output.find("{"), output.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(output[start : end + 1])
    except json.JSONDecodeError:
        return None
    fields = (
        ("input_i", "measured_I"),
        ("input_tp", "measured_TP"),
        ("input_lra", "measured_LRA"),
        ("input_thresh", "measured_thresh"),
        ("target_offset", "offset"),
    )
    if not all(source in data for source, _ in fields):
        return None
    return {alias: data[source] for source, alias in fields}


def loudnorm_filter(measurements: dict | None) -> str:
    """响度归一化的 -af 滤镜：有测量参数时走两遍线性模式，否则动态单通。

    单通 loudnorm 是动态处理，会把 48kHz 源重采样到 192kHz、且对整片增益估计偏保守；
    两遍 linear=true 按实测参数做纯增益，响度精确落在目标上（审查 M9）。
    """
    if measurements is None:
        return f"loudnorm={LOUDNORM_TARGET}"
    params = ":".join(f"{key}={value}" for key, value in measurements.items())
    return f"loudnorm={LOUDNORM_TARGET}:linear=true:{params}"


def build_loudnorm_command(ffmpeg_bin: str, video: Path, out_path: Path, measurements: dict | None):
    """第二遍（应用增益）的完整命令：视频流 copy 只重编码音频，输出统一 48kHz。"""
    return [
        ffmpeg_bin,
        "-y",
        "-loglevel",
        "error",
        "-i",
        str(video.resolve()),
        "-af",
        loudnorm_filter(measurements),
        "-ar",
        str(LOUDNORM_SAMPLE_RATE),
        "-c:v",
        "copy",
        "-c:a",
        "aac",
        "-b:a",
        "160k",
        "-movflags",
        "+faststart",
        str(out_path.resolve()),
    ]


def measure_loudness(video: Path) -> dict | None:
    """第一遍：跑 loudnorm 测量（不产出文件），返回解析出的实测参数。"""
    settings = get_settings()
    result = subprocess.run(
        [
            settings.ffmpeg_bin,
            "-hide_banner",
            "-i",
            str(video.resolve()),
            "-af",
            f"loudnorm={LOUDNORM_TARGET}:print_format=json",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        timeout=600,
    )
    if result.returncode != 0:
        raise RenderError(f"响度测量失败：\n{(result.stderr or result.stdout)[-800:]}")
    return parse_loudnorm_measurements(result.stderr or "")


def normalize_loudness(video: Path) -> float:
    """统一响度（PRD 第三阶段）：EBU R128 两遍 loudnorm，目标 -16 LUFS。

    第一遍测量整片实测响度，第二遍 linear 模式按实测参数加增益（响度准确落点，
    不做动态处理），输出统一 48kHz。视频流 copy 只重编码音频；返回归一化后的时长。
    有 BGM 与没有 BGM 的成片从此同一响度，多镜拼接的音量差也被拉平。
    """
    settings = get_settings()
    measurements = measure_loudness(video)
    normalized = video.with_name(video.stem + ".loudnorm.mp4")
    result = subprocess.run(
        build_loudnorm_command(settings.ffmpeg_bin, video, normalized, measurements),
        capture_output=True,
        text=True,
        timeout=600,
    )
    if result.returncode != 0 or not normalized.exists() or normalized.stat().st_size == 0:
        tail = (result.stderr or result.stdout)[-1200:]
        raise RenderError(f"统一响度失败：\n{tail}")
    normalized.replace(video)
    return probe_media_duration(video)


def run_video_qc(path: Path) -> dict:
    """对成片跑质量探测（黑帧 / 静音 / 规格），返回 core.video_qc.summarize_qc 的结果。

    blackdetect / silencedetect 是真实 ffmpeg 滤镜——只在真实导出的收尾运行，
    测试由 conftest 的假实现替换（不跑 ffmpeg）。
    """
    settings = get_settings()
    black_lines: list[str] = []
    silence_lines: list[str] = []
    try:
        black = subprocess.run(
            [
                settings.ffmpeg_bin,
                "-v",
                "info",
                "-i",
                str(path),
                "-vf",
                # pix_th 0.04：成片是深色主题（背景亮度约 6%），0.10 的默认阈值会把整片判成黑帧。
                "blackdetect=d=0.1:pix_th=0.04",
                "-an",
                "-f",
                "null",
                "-",
            ],
            capture_output=True,
            text=True,
            timeout=300,
        )
        black_lines = (black.stderr or "").splitlines()
        silence = subprocess.run(
            [
                settings.ffmpeg_bin,
                "-v",
                "info",
                "-i",
                str(path),
                "-af",
                "silencedetect=noise=-40dB:d=0.5",
                "-f",
                "null",
                "-",
            ],
            capture_output=True,
            text=True,
            timeout=300,
        )
        silence_lines = (silence.stderr or "").splitlines()
    except (subprocess.TimeoutExpired, FileNotFoundError) as error:
        raise RenderError(f"成片质量探测失败：{error.__class__.__name__}") from error

    return summarize_qc(
        probe=probe_video(path),
        black_runs=parse_blackdetect(black_lines),
        silence_runs=parse_silencedetect(silence_lines),
    )


def cleanup_tmp(max_age_hours: float = 24.0) -> None:
    """清掉 renders/tmp 里的陈旧产物（评审静帧、配音与导出的临时文件）。

    只删超过 max_age 的条目：API 与 worker 共用这个目录，并发进行中的导出 / 单镜渲染
    可能正在读写新文件，整目录 rmtree 有竞态；陈旧缓存按修改时间逐个删除。
    """
    tmp = renders_root() / "tmp"
    if not tmp.exists():
        return
    cutoff = time.time() - max_age_hours * 3600
    for entry in tmp.iterdir():
        try:
            if entry.is_file() and entry.stat().st_mtime < cutoff:
                entry.unlink()
            elif entry.is_dir():
                _prune_tree(entry, cutoff)
        except OSError:
            continue


def _prune_tree(directory: Path, cutoff: float) -> None:
    empty = True
    for entry in directory.iterdir():
        try:
            if entry.is_file() and entry.stat().st_mtime < cutoff:
                entry.unlink()
            elif entry.is_dir():
                _prune_tree(entry, cutoff)
            if entry.exists():
                empty = False
        except OSError:
            empty = False
            continue
    if empty:
        # os.rmdir 是原子的「空才删」：check 与删除之间并发写进来文件时直接失败跳过，
        # 不会像 rmtree 那样把并发写入的新内容一起端掉。
        try:
            directory.rmdir()
        except OSError:
            pass
