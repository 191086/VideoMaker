from app.services.tts import WordCue, build_cues, resolve_voice, split_cues


def test_split_cues_breaks_at_punctuation_and_merges_short_pieces() -> None:
    text = "首先，我们来看梯度下降的核心思想。它沿梯度反方向更新参数，直到收敛！"
    cues = split_cues(text)
    assert all(len(cue) <= 18 for cue in cues)
    assert "".join(cues).replace("，", "") == text.replace("，", "").replace("。", "").replace(
        "！", ""
    )


def test_split_cues_hard_cuts_long_sentences() -> None:
    long_text = "这是一段没有任何标点符号但是非常非常非常非常长的旁白文本用来测试硬切分逻辑是否正确"
    cues = split_cues(long_text, max_chars=12)
    assert all(len(cue) <= 12 for cue in cues)
    assert "".join(cues) == long_text


def test_build_cues_are_contiguous_and_fit_audio() -> None:
    text = "第一句话，第二句话。第三句话稍微长一点点，第四句收尾。"
    cues = build_cues(text, audio_duration=6.0)
    assert cues
    assert cues[0]["start"] >= 0.2
    for prev, cur in zip(cues, cues[1:], strict=False):
        assert abs(cur["start"] - prev["end"]) < 0.011
    assert cues[-1]["end"] <= 6.0 + 0.01


def test_resolve_voice_accepts_key_and_id() -> None:
    assert resolve_voice("yunxi") == "zh-CN-YunxiNeural"
    assert resolve_voice("zh-CN-XiaoxiaoNeural") == "zh-CN-XiaoxiaoNeural"
    assert resolve_voice(None) == "zh-CN-XiaoxiaoNeural"


def test_build_cues_uses_word_boundaries_when_available() -> None:
    words = [
        WordCue(0.1, 0.4, "梯度"),
        WordCue(0.5, 0.8, "下降"),
        WordCue(1.0, 1.3, "是"),
        WordCue(1.4, 1.7, "什么"),
    ]
    cues = build_cues("梯度下降是什么", 2.0, words=words)
    assert len(cues) == 1
    assert cues[0]["start"] == 0.1
    assert cues[0]["end"] == 1.7
    assert cues[0]["text"] == "梯度下降是什么"


def test_build_cues_splits_at_sentence_boundary_from_words() -> None:
    words = [
        WordCue(0.1, 0.5, "梯度"),
        WordCue(0.6, 1.0, "下降。"),
        WordCue(1.4, 1.8, "继续"),
    ]
    cues = build_cues("梯度下降。继续", 2.0, words=words)
    assert [cue["text"] for cue in cues] == ["梯度下降。", "继续"]
    assert cues[0]["end"] >= 1.0
    assert cues[1]["start"] == 1.4


def test_word_cues_never_overlap_even_with_min_cue() -> None:
    words = [
        WordCue(0.0, 0.2, "短。"),
        WordCue(0.3, 0.6, "下一句。"),
    ]
    cues = build_cues("短。下一句。", 1.0, words=words, min_cue=1.0)
    assert len(cues) == 2
    assert cues[0]["end"] <= cues[1]["start"]
