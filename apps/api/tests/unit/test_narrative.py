"""叙事节拍模板（PRD 第三阶段）的纯逻辑：解析、payload 与目录。"""

from app.core.narrative import (
    NARRATIVE_PATTERNS,
    narrative_payload,
    narrative_reference,
    resolve_pattern,
)


def test_three_patterns_with_distinct_beats() -> None:
    assert set(NARRATIVE_PATTERNS) == {"puzzle", "derivation", "comparison"}
    beats = {key: pattern.beats for key, pattern in NARRATIVE_PATTERNS.items()}
    # 三种节拍的揭示顺序互不相同（谜题型有反转，推导型有展开，对比型有差异聚焦）。
    assert beats["puzzle"] != beats["derivation"] != beats["comparison"]
    assert any("谜题" in beat for beat in beats["puzzle"])
    assert any("推导" in beat or "展开" in beat for beat in beats["derivation"])
    assert any("差异" in beat for beat in beats["comparison"])


def test_resolve_pattern_is_none_safe() -> None:
    assert resolve_pattern(None) is None
    assert resolve_pattern("") is None
    assert resolve_pattern("unknown-key") is None
    assert resolve_pattern("puzzle").label == "谜题型"


def test_payload_carries_beats_in_order() -> None:
    payload = narrative_payload(NARRATIVE_PATTERNS["puzzle"])
    assert payload["key"] == "puzzle"
    assert payload["beats"][0].startswith("谜题")
    assert payload["beats"][-1].startswith("收束")


def test_reference_lists_all_patterns() -> None:
    text = narrative_reference()
    for pattern in NARRATIVE_PATTERNS.values():
        assert pattern.label in text
        assert f"narrative_pattern={pattern.key}" in text
