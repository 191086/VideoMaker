"""背景音乐（PRD §5.7.3）：参数规范化与混音计划（纯逻辑，无 I/O、不真跑 FFmpeg）。"""

from app.core.music import afade_filter, mix_plan, normalize_music, trim_filter


def test_normalize_music_clamps_and_drops_defaults() -> None:
    assert normalize_music(None) == {}
    assert normalize_music({}) == {}
    # 越界钳制；缺省值不入存储形态（历史数据不会多出键）。
    music = normalize_music(
        {"key": " assets/a.mp3 ", "volume": 2, "fadeIn": -3, "fadeOut": 99, "trimStart": 4}
    )
    assert music == {
        "key": "assets/a.mp3",
        "volume": 1.0,
        "fadeIn": 0,
        "fadeOut": 10.0,
        "trimStart": 4.0,
        "loop": True,
    }
    trimmed = normalize_music({"key": "k", "trimStart": 2, "trimEnd": 9})
    assert trimmed["trimEnd"] == 9.0 and trimmed["loop"] is True
    assert normalize_music({"key": "k", "loop": False})["loop"] is False


def test_mix_plan_trims_and_loops_to_the_project_length() -> None:
    # 裁剪段 10~30（20 秒），片长 70：循环 ceil(70/20)-1 = 3 次铺满。
    plan = mix_plan(
        {"key": "k", "trimStart": 10, "trimEnd": 30, "volume": 0.3, "loop": True},
        total=70,
        source_duration=60,
    )
    assert (plan.trim_start, plan.trim_end, plan.loop_segments) == (10.0, 30.0, 3)
    assert plan.volume == 0.3
    assert plan.segment == 20.0
    # 滤镜链分工：裁剪在 trim_filter（先裁后循环，见 mix_music），包络在 afade_filter。
    assert trim_filter(plan) == "atrim=start=10.000:end=30.000,asetpts=PTS-STARTPTS"
    assert afade_filter(plan) == "volume=0.300"

    # 不循环：BGM 播一段就结束（amix duration=first 以成片为准）；没设裁剪就不加 atrim。
    once = mix_plan({"key": "k", "loop": False}, total=60, source_duration=20)
    assert once.loop_segments == 0
    assert once.trim_end is None
    assert trim_filter(once) == ""


def test_mix_plan_loop_repeats_the_trimmed_segment() -> None:
    """回归（审查 M1）：循环必须重复「从 trimStart 起的裁剪段」，不是全局裁时间流。

    10s 素材、裁 2~5s（段长 3）、片长 12s：循环 ceil(12/3)-1 = 3 次，共 4 段铺满 12s。
    """
    plan = mix_plan(
        {"key": "k", "trimStart": 2, "trimEnd": 5, "loop": True},
        total=12,
        source_duration=10,
    )
    assert (plan.trim_start, plan.trim_end, plan.segment, plan.loop_segments) == (2.0, 5.0, 3.0, 3)
    assert plan.loop_segments * plan.segment + plan.segment >= 12
    assert trim_filter(plan) == "atrim=start=2.000:end=5.000,asetpts=PTS-STARTPTS"


def test_mix_plan_fades_align_with_the_project_end() -> None:
    plan = mix_plan(
        {"key": "k", "fadeIn": 2, "fadeOut": 4},
        total=60,
        source_duration=120,
    )
    assert (plan.fade_in_duration, plan.fade_out_start, plan.fade_out_duration) == (
        2.0,
        56.0,
        4.0,
    )
    assert afade_filter(plan) == (
        "volume=0.500,afade=t=in:st=0.000:d=2.000,afade=t=out:st=56.000:d=4.000"
    )
    # 淡出对齐的是成片结尾（循环铺满后的时间线），不是单段素材的结尾。
    looped = mix_plan(
        {"key": "k", "trimStart": 2, "trimEnd": 5, "fadeOut": 2}, total=12, source_duration=10
    )
    assert "afade=t=out:st=10.000:d=2.000" in afade_filter(looped)
    # 片长比淡入淡出还短：各砍到片长的一半。
    short = mix_plan({"key": "k", "fadeIn": 5, "fadeOut": 5}, total=6, source_duration=60)
    assert (short.fade_in_duration, short.fade_out_start, short.fade_out_duration) == (
        3.0,
        3.0,
        3.0,
    )


def test_mix_plan_rejects_empty_segments_and_missing_music() -> None:
    assert mix_plan(None, total=60, source_duration=30) is None
    assert mix_plan({}, total=60, source_duration=30) is None
    # trimEnd <= trimStart：钳到最短 0.5 秒的段，而不是报错。
    plan = mix_plan({"key": "k", "trimStart": 20, "trimEnd": 20}, total=60, source_duration=30)
    assert (plan.trim_start, plan.trim_end) == (20.0, 20.5)
    assert mix_plan({"key": "k"}, total=0, source_duration=30) is None


def test_mix_plan_clamps_trim_end_to_source_duration() -> None:
    """trimEnd 超出素材时长时钳回素材末尾（回归：段长按虚构终点算，循环次数铺不满）。

    素材 10s、裁 2~99：实际可用段是 2~10（8s）；片长 30 → 循环 ceil(30/8)-1 = 3。
    """
    plan = mix_plan({"key": "k", "trimStart": 2, "trimEnd": 99}, total=30, source_duration=10)
    assert (plan.trim_start, plan.trim_end, plan.segment) == (2.0, 10.0, 8.0)
    assert plan.loop_segments == 3
    assert trim_filter(plan) == "atrim=start=2.000:end=10.000,asetpts=PTS-STARTPTS"

    # 起点就在素材末尾之外：裁剪段为空 → 视为没有 BGM（None），不报错。
    assert (
        mix_plan({"key": "k", "trimStart": 20, "trimEnd": 30}, total=60, source_duration=10) is None
    )

    # 起点贴着素材末尾：退到剩余的短段。
    tail = mix_plan({"key": "k", "trimStart": 9, "trimEnd": 99}, total=30, source_duration=10)
    assert (tail.trim_start, tail.trim_end, tail.segment) == (9.0, 10.0, 1.0)
