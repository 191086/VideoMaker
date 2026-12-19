"""配音（edge-tts）与字幕切分。"""

from __future__ import annotations

import re
import subprocess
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


class TTSError(Exception):
    pass


@dataclass
class WordCue:
    """edge-tts 的词级时间戳（秒）。"""

    start: float
    end: float
    text: str

    def as_dict(self) -> dict:
        return {"start": round(self.start, 3), "end": round(self.end, 3), "text": self.text}


@dataclass
class SpeechResult:
    duration: float
    words: list[WordCue]


def resolve_voice(name: str | None) -> str:
    settings = get_settings()
    voice = (name or settings.tts_voice or "").strip()
    if not voice:
        return VOICES["xiaoxiao"]
    if voice in VOICES:
        return VOICES[voice]
    if voice.startswith("zh-CN-"):
        return voice
    raise TTSError(f"不支持的音色：{voice}，可用：{', '.join(VOICES)}")


async def synthesize_speech(text: str, voice: str, out_path: Path) -> SpeechResult:
    """合成语音到 out_path（mp3），返回音频时长与词级时间戳。"""
    text = text.strip()
    if not text:
        raise TTSError("旁白为空，无法配音")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    communicate = edge_tts.Communicate(text, voice, boundary="WordBoundary")
    audio = bytearray()
    words: list[WordCue] = []
    try:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio.extend(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start = chunk["offset"] / 10_000_000
                end = start + chunk["duration"] / 10_000_000
                words.append(WordCue(start=start, end=end, text=chunk["text"]))
    except Exception as error:  # noqa: BLE001 - edge-tts 的异常类型不稳定
        raise TTSError(f"edge-tts 合成失败：{error.__class__.__name__}: {error}") from error
    if not audio:
        raise TTSError("edge-tts 未返回音频数据")
    out_path.write_bytes(bytes(audio))
    return SpeechResult(duration=probe_duration(out_path), words=words)


def probe_duration(path: Path) -> float:
    ffprobe = get_settings().ffprobe_bin
    try:
        result = subprocess.run(
            [
                ffprobe,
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
            check=True,
            timeout=30,
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, FileNotFoundError) as error:
        raise TTSError(f"无法读取音频时长：{error}") from error
    try:
        return float(result.stdout.strip())
    except ValueError as error:
        raise TTSError(f"ffprobe 返回了无法解析的时长：{result.stdout!r}") from error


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


async def synthesize(text: str, voice: str, out_path: Path) -> tuple[float, list[dict]]:
    """合成语音并生成字幕，返回 (音频时长, 字幕条目)。"""
    result = await synthesize_speech(text, voice, out_path)
    return result.duration, build_cues(text, result.duration, words=result.words)


__all__ = [
    "TTSError",
    "VOICES",
    "SpeechResult",
    "WordCue",
    "build_cues",
    "probe_duration",
    "resolve_voice",
    "split_cues",
    "synthesize",
    "synthesize_speech",
]
