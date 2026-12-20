"""发布辅助（PRD §5.8.5）的纯逻辑：平台规格检查与文案极限词提醒。"""

from app.core.publish import aspect_of, banned_word_hits, spec_check


def test_spec_check_passes_the_matching_platform() -> None:
    assert (
        spec_check(platform="douyin", duration=90, width=1080, height=1920, bitrate_mbps=10) == []
    )
    assert (
        spec_check(platform="bilibili", duration=600, width=1920, height=1080, bitrate_mbps=10)
        == []
    )


def test_spec_check_reports_resolution_and_bitrate() -> None:
    problems = spec_check(platform="bilibili", duration=90, width=1080, height=1920, bitrate_mbps=2)
    codes = [problem["code"] for problem in problems]
    assert codes == ["resolution", "bitrate"]
    # 分辨率问题提示按平台画幅新建项目（画幅是项目级的一次性选择）。
    assert "1920×1080" in problems[0]["message"]
    # 「按比例推荐」不判分辨率，只判码率。
    assert spec_check(platform="auto", duration=90, width=1080, height=1920, bitrate_mbps=2) == [
        {"code": "bitrate", "message": "码率约 2.0 Mbps，低于推荐的 8 Mbps"}
    ]


def test_spec_check_limits_and_missing_video() -> None:
    assert (
        spec_check(platform="douyin", duration=6000, width=1080, height=1920, bitrate_mbps=10)[0][
            "code"
        ]
        == "too_long"
    )
    assert spec_check(platform="douyin", duration=0, width=0, height=0, bitrate_mbps=None) == [
        {"code": "no_video", "message": "还没有成功导出的成片"}
    ]


def test_banned_words_are_flagged_not_replaced() -> None:
    assert banned_word_hits("全网最好的 GAE 讲解，100% 帮你过面试") == ["最好", "100%"]
    assert banned_word_hits("一条平平无奇的算法讲解") == []
    # 空白不影响匹配。
    assert banned_word_hits("这是 最 好 的") == ["最好"]


def test_aspect_of_reduces_by_gcd() -> None:
    assert aspect_of(1080, 1920) == "9:16"
    assert aspect_of(1920, 1080) == "16:9"
