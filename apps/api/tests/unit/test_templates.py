

def test_every_template_declares_narration_beats() -> None:
    """叙事留白节拍（PRD §5.7.4）：每个内置模板都声明 lead_in / outro，且在 0~3 秒内。"""
    from app.core.templates import CONTENT_TEMPLATES, MAX_BEAT_SECONDS

    for key, spec in CONTENT_TEMPLATES.items():
        assert 0 <= spec.lead_in <= MAX_BEAT_SECONDS, (key, spec.lead_in)
        assert 0 <= spec.outro <= MAX_BEAT_SECONDS, (key, spec.outro)
    # 钩子型模板的开场留白比推导型长（画面先建立，旁白后进）。
    assert CONTENT_TEMPLATES["concept"].lead_in >= CONTENT_TEMPLATES["derivation"].lead_in


def test_silence_for_shot_applies_lead_and_outro() -> None:
    from app.core.templates import silence_for_shot

    beats = (0.8, 0.6)
    assert silence_for_shot(beats, 0, 6) == (0.8, 0.0)
    assert silence_for_shot(beats, 3, 6) == (0.0, 0.0)
    assert silence_for_shot(beats, 5, 6) == (0.0, 0.6)
    # 单镜项目同时拿到首尾节拍；负数被钳到 0。
    assert silence_for_shot(beats, 0, 1) == (0.8, 0.6)
    assert silence_for_shot((-1.0, 99.0), 0, 2) == (0.0, 0.0)
    assert silence_for_shot((-1.0, 99.0), 1, 2) == (0.0, 3.0)
