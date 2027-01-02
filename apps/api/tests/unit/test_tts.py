"""配音的发声参数解析（PRD §5.7.1）：风格预设、语速归一化与优先级。不调用 edge-tts。"""

import pytest

from app.core.config import get_settings
from app.services.tts import (
    MAX_RATE,
    MIN_RATE,
    VOICE_STYLES,
    normalize_rate,
    resolve_speech,
    resolve_voice,
)


def test_voice_styles_cover_the_prd_list() -> None:
    """PRD §5.7.1 的四种声音风格都要有预设，每种带自己的音色与语速。"""
    assert [style.label for style in VOICE_STYLES.values()] == [
        "专业技术讲解",
        "自然口语",
        "教学讲解",
        "短视频节奏",
    ]
    voices = {style.voice for style in VOICE_STYLES.values()}
    assert voices <= {resolve_voice(key) for key in ("xiaoxiao", "xiaoyi", "yunxi", "yunyang")}
    # 语速都归一化过、各不相同（风格之间要听得出区别）。
    rates = {style.rate for style in VOICE_STYLES.values()}
    assert rates <= {f"{r:+d}%" for r in range(MIN_RATE, MAX_RATE + 1)}
    assert len(rates) == len(VOICE_STYLES)


def test_normalize_rate() -> None:
    assert normalize_rate(None) == "+0%"
    assert normalize_rate(0) == "+0%"
    assert normalize_rate(10) == "+10%"
    assert normalize_rate(-20) == "-20%"
    assert normalize_rate("+5%") == "+5%"
    assert normalize_rate("-25%") == "-25%"
    # 超范围钳制，不报错：界面档位之外的手输也要能用。
    assert normalize_rate(999) == f"+{MAX_RATE}%"
    assert normalize_rate(-999) == f"{MIN_RATE}%"


def test_resolution_prefers_explicit_over_style_over_stored() -> None:
    default = resolve_voice(None)
    # 什么都不给：系统缺省音色 + 正常语速，没有风格。
    fallback = resolve_speech()
    assert fallback.voice == default and fallback.rate == "+0%" and fallback.style is None
    # 风格预设：音色与语速都来自预设。
    styled = resolve_speech(style="professional")
    assert styled.voice == VOICE_STYLES["professional"].voice
    assert styled.rate == VOICE_STYLES["professional"].rate
    assert styled.style == "professional"
    # 显式音色 / 语速单独覆盖风格，风格的音量 / 音调仍生效。
    overridden = resolve_speech(voice="xiaoxiao", rate=-20, style="professional")
    assert overridden.voice == resolve_voice("xiaoxiao")
    assert overridden.rate == "-20%"
    assert overridden.volume == styled.volume and overridden.pitch == styled.pitch
    assert overridden.style == "professional"
    # 不传参数时分镜沿用上次配音实际发出的取值（重新配音保持一致）：
    # 上次的显式语速优先于风格的缺省语速，音量 / 音调仍来自上次的风格。
    repeat = resolve_speech(
        stored_voice="zh-CN-XiaoxiaoNeural", stored_style="teaching", stored_rate="-8%"
    )
    assert repeat.voice == "zh-CN-XiaoxiaoNeural"
    assert repeat.rate == "-8%" and repeat.style == "teaching"
    # 上次没有风格的：沿用上次的音色与语速。
    plain = resolve_speech(stored_voice="zh-CN-XiaoxiaoNeural", stored_rate="+15%")
    assert plain.voice == "zh-CN-XiaoxiaoNeural" and plain.rate == "+15%" and plain.style is None
    # 显式参数完全覆盖存储值。
    fresh = resolve_speech(style="energetic", stored_style="natural", stored_rate="+0%")
    assert fresh.style == "energetic" and fresh.rate == VOICE_STYLES["energetic"].rate
    # 不认识的风格或音色报 ValueError（用户输入错误 → 400；TTSError 是合成失败 → 502）。
    with pytest.raises(ValueError):
        resolve_speech(style="whisper")
    with pytest.raises(ValueError):
        normalize_rate("快一点")
    with pytest.raises(ValueError):
        resolve_voice("旁白之声")
    # 缺省音色来自设置（TTS_VOICE）。
    assert fallback.voice == get_settings().tts_voice
