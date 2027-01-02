"""配音（edge-tts）与字幕切分。

外部环节不阻塞事件循环：edge-tts 合成带超时（asyncio.wait_for），ffprobe 探测与
ffmpeg 补留白是 asyncio 子进程（超时或取消直接 kill）——重活在外部进程里，Python
只是等，不需要进程池，取消拿得到子进程句柄（长任务的取消语义依赖这一点）。
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from pathlib import Path

import edge_tts

from app.core.config import get_settings

# 可用的中文音色（可传 key 或完整 voice id）
VOICES: dict[str, str] = {
    "xiaoxiao": "zh-CN-XiaoxiaoNeural",  # 女声，温和自然
    "xiaoyi": "zh-CN-XiaoyiNeural",  # 女声，活泼
    "yunxi": "zh-CN-YunxiNeural",  # 男声，年轻
    "yunyang": "zh-CN-YunyangNeural",  # 男声，新闻播报
}

_CUE_BREAK = re.compile(r"[，。！？；、,.!?;:\n]+")
_SENTENCE_END = re.compile(r"[，。！？；、,.!?;:]")

# 语速的取值范围（相对正常的百分比偏移）：edge-tts 接受更宽的范围，但太快就听不清了。
MIN_RATE = -50
MAX_RATE = 50


@dataclass(frozen=True)
class VoiceStyle:
    """声音风格预设（PRD §5.7.1）：音色 + 语速 + 音量 / 音调的一组缺省值。

    用户选风格即可；音色与语速仍可以单独覆盖。
    """

    key: str
    label: str
    voice: str
    rate: str
    volume: str = "+0%"
    pitch: str = "+0Hz"


# 四种风格与 PRD §5.7.1 列出的声音风格一一对应。
VOICE_STYLES: dict[str, VoiceStyle] = {
    "professional": VoiceStyle(
        "professional", "专业技术讲解", VOICES["yunyang"], "-8%", pitch="-2Hz"
    ),
    "natural": VoiceStyle("natural", "自然口语", VOICES["xiaoxiao"], "+0%"),
    "teaching": VoiceStyle("teaching", "教学讲解", VOICES["xiaoyi"], "-4%"),
    "energetic": VoiceStyle("energetic", "短视频节奏", VOICES["xiaoyi"], "+10%", volume="+8%"),
}


@dataclass(frozen=True)
class SpeechOptions:
    """一次合成实际使用的发声参数（rate 等都是 edge-tts 的格式）。"""

    voice: str
    rate: str
    volume: str
    pitch: str
    style: str | None


def normalize_rate(value: int | str | None) -> str:
    """语速归一化成 edge-tts 的格式：整数百分比偏移（-50~50）→ "+10%" / "-10%" / "+0%"。

    已经是 "+10%" 这类字符串的原样归一化（钳制范围）；None 视为默认语速。
    格式不合法抛 ValueError（用户输入错误 → 400），与合成本身的失败（TTSError → 502）区分开。
    """
    if value is None:
        return "+0%"
    if isinstance(value, str):
        text = value.strip()
        if re.fullmatch(r"[+-]?\d{1,3}%", text):
            number = int(text.rstrip("%"))
        else:
            raise ValueError(f"语速格式不合法：{value}，应为 -50~50 的百分比偏移")
    else:
        number = int(value)
    number = max(MIN_RATE, min(MAX_RATE, number))
    return f"+{number}%" if number >= 0 else f"{number}%"


def resolve_speech(
    voice: str | None = None,
    style: str | None = None,
    rate: int | str | None = None,
    *,
    stored_voice: str | None = None,
    stored_style: str | None = None,
    stored_rate: str | None = None,
) -> SpeechOptions:
    """解析一次配音实际使用的发声参数（纯逻辑，无 I/O）。

    这次显式选了风格：整套预设生效（音色 / 语速 / 音量 / 音调），显式的音色 / 语速可以单独覆盖它，
    分镜上次配音的取值不再参与。没选风格：沿用分镜上次配音实际发出的音色与语速（重新配音保持一致），
    音量 / 音调仍来自上次的风格；什么都没存过才是系统缺省（音色取 TTS_VOICE 设置，语速正常）。
    不认识的风格或音色抛 ValueError（用户输入错误 → 400）。
    """
    style_key = style if style is not None else stored_style
    preset = VOICE_STYLES.get(style_key) if style_key else None
    if style_key and preset is None:
        raise ValueError(f"不支持的配音风格：{style_key}，可用：{', '.join(VOICE_STYLES)}")
    if style is not None:
        raw_voice = voice or preset.voice
        raw_rate = preset.rate if rate is None else rate
    else:
        raw_voice = voice or stored_voice
        raw_rate = rate if rate is not None else stored_rate
    return SpeechOptions(
        voice=resolve_voice(raw_voice),
        rate=normalize_rate(raw_rate),
        volume=preset.volume if preset else "+0%",
        pitch=preset.pitch if preset else "+0Hz",
        style=preset.key if preset else None,
    )


class TTSError(Exception):
    pass


@dataclass
class WordCue:
    """edge-tts 的词级时间戳（秒）。"""

    start: float
    end: float
    text: str

    def offset(self, lead: float) -> WordCue:
        """叙事留白把语音整体后移：词级时间戳跟着平移，动画的 word 锚点仍对得上语音。"""
        return WordCue(start=self.start + lead, end=self.end + lead, text=self.text)

    def as_dict(self) -> dict:
        return {"start": round(self.start, 3), "end": round(self.end, 3), "text": self.text}


@dataclass
class SpeechResult:
    """edge-tts 的合成产物：词级时间戳。音频已写到 out_path，时长用 probe_duration 探测。"""

    words: list[WordCue]


def resolve_voice(name: str | None) -> str:
    """VOICES 的 key 或 zh-CN- 开头的完整音色 id；缺省取 TTS_VOICE 设置。

    不认识的名字抛 ValueError（用户输入错误 → 400，与风格 / 语速同一口径）；
    TTSError 留给合成本身的失败（→ 502）。
    """
    settings = get_settings()
    voice = (name or settings.tts_voice or "").strip()
    if not voice:
        return VOICES["xiaoxiao"]
    if voice in VOICES:
        return VOICES[voice]
    if voice.startswith("zh-CN-"):
        return voice
    raise ValueError(f"不支持的音色：{voice}，可用：{', '.join(VOICES)}")


async def synthesize_speech(
    text: str,
    voice: str,
    out_path: Path,
    *,
    rate: str = "+0%",
    volume: str = "+0%",
    pitch: str = "+0Hz",
) -> SpeechResult:
    """合成语音到 out_path（mp3），返回词级时间戳。

    rate / volume / pitch 是 edge-tts 的格式（如 "+10%"、"-2Hz"），由 resolve_speech 归一化。
    合成带 tts_timeout 上限：edge-tts 是异步流但可能挂死，超时按 TTSError 处理。
    """
    text = text.strip()
    if not text:
        raise TTSError("旁白为空，无法配音")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    async def stream() -> SpeechResult:
        communicate = edge_tts.Communicate(
            text, voice, rate=rate, volume=volume, pitch=pitch, boundary="WordBoundary"
        )
        audio = bytearray()
        words: list[WordCue] = []
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio.extend(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start = chunk["offset"] / 10_000_000
                end = start + chunk["duration"] / 10_000_000
                words.append(WordCue(start=start, end=end, text=chunk["text"]))
        if not audio:
            raise TTSError("edge-tts 未返回音频数据")
        out_path.write_bytes(bytes(audio))
        return SpeechResult(words=words)

    timeout = get_settings().tts_timeout
    try:
        return await asyncio.wait_for(stream(), timeout=timeout)
    except TimeoutError as error:
        raise TTSError(f"edge-tts 合成超时（{timeout:.0f} 秒），已中断") from error
    except TTSError:
        raise
    except Exception as error:  # noqa: BLE001 - edge-tts 的异常类型不稳定
        raise TTSError(f"edge-tts 合成失败：{error.__class__.__name__}: {error}") from error


async def _run_process(args: list[str], *, timeout: float, what: str) -> str:
    """跑一个外部命令（asyncio 子进程），返回 stdout。超时或取消直接 kill 后再收尸。

    超时按 TTSError 处理（取消则原样上抛 CancelledError，让长任务的取消语义接管）。
    """
    try:
        proc = await asyncio.create_subprocess_exec(
            *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
    except FileNotFoundError as error:
        raise TTSError(f"{what}不可用（{args[0]}）：{error}") from error
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except TimeoutError as error:
        proc.kill()
        await proc.wait()
        raise TTSError(f"{what}超时（{timeout:.0f} 秒），已终止") from error
    except asyncio.CancelledError:
        proc.kill()
        await proc.wait()
        raise
    if proc.returncode != 0:
        detail = stderr.decode(errors="replace").strip() or f"退出码 {proc.returncode}"
        raise TTSError(f"{what}失败：{detail}")
    return stdout.decode()


async def probe_duration(path: Path) -> float:
    """ffprobe 探测音频时长（秒）。上限 30 秒，超时 kill。"""
    result = await _run_process(
        [
            get_settings().ffprobe_bin,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "csv=p=0",
            str(path),
        ],
        timeout=30.0,
        what="读取音频时长",
    )
    try:
        return float(result.strip())
    except ValueError as error:
        raise TTSError(f"ffprobe 返回了无法解析的时长：{result!r}") from error


def split_cues(text: str, max_chars: int = 22) -> list[str]:
    """按标点切成字幕短句，过长的硬切（渲染层会按画布宽度自动换行），过短的向后合并。"""
    pieces = [p.strip() for p in _CUE_BREAK.split(text) if p.strip()]
    cues: list[str] = []
    for piece in pieces:
        while len(piece) > max_chars:
            cues.append(piece[:max_chars])
            piece = piece[max_chars:]
        if piece:
            cues.append(piece)
    # 合并过短的句子（≤ 6 字）到下一句
    merged: list[str] = []
    pending = ""
    for cue in cues:
        pending = f"{pending}，{cue}" if pending else cue
        if len(pending) >= 6 or len(pending) >= max_chars:
            merged.append(pending)
            pending = ""
    if pending:
        if merged and len(merged[-1]) + len(pending) <= max_chars:
            merged[-1] = f"{merged[-1]}，{pending}"
        else:
            merged.append(pending)
    return merged


def _cues_from_words(
    words: list[WordCue], *, max_chars: int = 22, min_cue: float = 0.8
) -> list[dict]:
    """用 edge-tts 的词级时间戳切字幕：按标点 / 长度聚合，时间取真实语音边界。"""
    cues: list[dict] = []
    buffer: list[WordCue] = []

    def flush() -> None:
        if not buffer:
            return
        start = buffer[0].start
        end = buffer[-1].end
        text = "".join(word.text for word in buffer).strip()
        if text:
            cues.append(
                {
                    "start": round(start, 3),
                    "end": round(max(end, start + min_cue), 3),
                    "text": text,
                }
            )
        buffer.clear()

    for word in words:
        buffer.append(word)
        text = "".join(item.text for item in buffer)
        if len(text) >= max_chars or _SENTENCE_END.search(word.text):
            flush()
    flush()
    # min_cue 可能让短句压到下一句；钳到下一句开始前，避免字幕层跳句。
    for i in range(len(cues) - 1):
        if cues[i]["end"] > cues[i + 1]["start"]:
            cues[i]["end"] = max(cues[i]["start"] + 0.1, cues[i + 1]["start"] - 0.01)
            cues[i]["end"] = round(cues[i]["end"], 3)
    return cues


def build_cues(
    text: str,
    audio_duration: float,
    *,
    lead: float = 0.2,
    min_cue: float = 1.0,
    words: list[WordCue] | None = None,
) -> list[dict]:
    """把旁白切分成带时间的字幕条目。

    优先使用 edge-tts 的词级时间戳；没有时间戳时回退到按字符数比例估算。
    """
    if words:
        return _cues_from_words(words, min_cue=min_cue)
    cues = split_cues(text)
    if not cues:
        return []
    usable = max(0.5, audio_duration - lead - 0.2)
    total = sum(len(c) for c in cues) or 1
    result: list[dict] = []
    cursor = lead
    for cue in cues:
        duration = max(min_cue, usable * len(cue) / total)
        result.append({"start": round(cursor, 2), "end": round(cursor + duration, 2), "text": cue})
        cursor += duration
    return result


async def apply_silence(path: Path, lead: float, tail: float, source_duration: float) -> float:
    """给音频首尾补静默（叙事留白，PRD §5.7.4），返回补完后的时长。

    lead 是第一镜旁白前的留白（画面先建立），tail 是末镜的收束静默；滤镜链是
    adelay（前置，毫秒、按声道重复）+ apad（尾部补齐）。lead/tail 都为 0 时原样返回。
    补完后再探测一次得到真实时长。上限 60 秒，超时 kill。
    """
    if lead <= 0 and tail <= 0:
        return source_duration
    filters = []
    if lead > 0:
        filters.append(f"adelay={int(lead * 1000)}")
    if tail > 0:
        filters.append(f"apad=pad_dur={tail:.3f}")
    padded = path.with_suffix(".padded.mp3")
    await _run_process(
        [
            get_settings().ffmpeg_bin,
            "-y",
            "-v",
            "error",
            "-i",
            str(path),
            "-af",
            ",".join(filters),
            str(padded),
        ],
        timeout=60.0,
        what="补叙事留白",
    )
    padded.replace(path)
    return await probe_duration(path)


__all__ = [
    "TTSError",
    "VOICES",
    "VOICE_STYLES",
    "SpeechOptions",
    "VoiceStyle",
    "normalize_rate",
    "resolve_speech",
    "SpeechResult",
    "WordCue",
    "apply_silence",
    "build_cues",
    "probe_duration",
    "resolve_voice",
    "split_cues",
    "synthesize_speech",
]
