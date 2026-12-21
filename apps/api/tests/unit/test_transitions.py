"""转场的规划与拼接滤镜图（纯逻辑，不执行 FFmpeg）。"""

import re

import pytest

from app.core.transitions import (
    Transition,
    plan_transitions,
    planned_transition,
    transition_filter_graph,
)


def scene(kind: str = "none", duration: float = 0) -> dict:
    return {"transition": {"type": kind, "duration": duration}}


def test_planned_transition_reads_the_incoming_shots_transition() -> None:
    assert planned_transition(scene("fade", 0.4)) == Transition("fade", 0.4)
    assert planned_transition(scene("slide", 0.8)) == Transition("slideleft", 0.8)
    assert planned_transition(scene("wipe", 0.5)) == Transition("wipeleft", 0.5)
    # 没写时长就取该方式的默认时长；没有转场、缺省或场景为空都是 None。
    assert planned_transition(scene("fade", 0)) == Transition("fade", 0.4)
    assert planned_transition(scene("wipe")) == Transition("wipeleft", 0.5)
    assert planned_transition(scene()) is None
    assert planned_transition({"transition": {"type": "spin"}}) is None
    assert planned_transition({}) is None
    assert planned_transition(None) is None


def test_plan_transitions_keeps_each_transition_within_half_of_both_neighbours() -> None:
    scenes = [
        scene("fade", 0.4),
        scene("slide", 3),
        scene("none"),
        scene("wipe", 0.5),
        scene("fade", 0.4),
    ]
    lengths = [8, 4, 10, 1, 0.08]
    planned = plan_transitions(lengths, scenes)
    assert planned[0] == Transition("fade", 0.4)
    # 3 秒的叠化放不进 4 秒的镜头：压到相邻两镜里较短那镜的一半。
    assert planned[1] == Transition("slideleft", 2)
    assert planned[2] is None
    # 1 秒的镜头：0.5 秒的擦除正好是它的一半，保留。
    assert planned[3] == Transition("wipeleft", 0.5)
    # 镜头太短（0.08 秒）：压到一半后不足两三帧，按硬切处理。
    assert planned[4] is None
    with pytest.raises(ValueError, match="数量不一致"):
        plan_transitions([1, 2], [{}])


def test_filter_graph_overlaps_neighbours_and_counts_the_total() -> None:
    lengths = [8.0, 10.0, 6.0]
    transitions = [
        Transition("fade", 0.4),  # 第一镜从黑场进入
        Transition("slideleft", 0.5),
        None,  # 第三镜硬切
    ]
    graph, total = transition_filter_graph(lengths, transitions, size=(1080, 1920), fps=30)

    # 成片时长 = 各镜之和 − 各处叠化时长（第一镜的黑场整段用掉，不多出时间）。
    assert total == pytest.approx(8.0 + 10.0 - 0.5 + 6.0)
    assert "color=c=black:s=1080x1920:r=30:d=0.400000" in graph
    assert "xfade=transition=fade:duration=0.400000:offset=0,fps=30[x_v0]" in graph
    # 第二处的 offset 是累计时长减去叠化时长：8 − 0.5。
    assert "xfade=transition=slideleft:duration=0.500000:offset=7.500000,fps=30[x_v1]" in graph
    assert "[x_a0][a1]acrossfade=d=0.500000[x_a1]" in graph
    # 硬切处用 concat；画面与声音各走一条链。
    assert "[x_v1][v2]concat=n=2:v=1:a=0,fps=30[x_v2]" in graph
    assert "[x_a1][a2]concat=n=2:v=0:a=1[x_a2]" in graph
    # 每路输入都统一了尺寸、像素格式、帧率与时间基；黑场片段与每段合成的输出也是。
    assert graph.count("format=yuv420p,fps=30[") == 3
    assert graph.count(",fps=30[") == 7
    assert graph.count("aformat=sample_rates=48000:channel_layouts=stereo") == 3
    # 滤镜图里每个输出标签只定义一次，被引用时都已经定义过（输入片段自带的标签除外）。
    chains = graph.split(";\n")
    sources = {"lead_v", "lead_a"} | {f"{kind}{index}" for index in range(3) for kind in ("v", "a")}
    defined: dict[str, int] = {}
    for index, chain in enumerate(chains):
        labels = re.findall(r"\[([a-z_]\w*)\]", chain)
        assert labels[-1] not in defined
        defined[labels[-1]] = index
        for label in labels[:-1]:
            if label not in sources:
                assert defined[label] < index, f"{label} 在定义之前被引用"
    assert defined["out_v"] == len(chains) - 2
    assert defined["out_a"] == len(chains) - 1
    assert chains[-1] == "[x_a2]anull[out_a]"


def test_filter_graph_rejects_missing_transitions() -> None:
    with pytest.raises(ValueError, match="没有转场"):
        transition_filter_graph([5.0], [None], size=(1080, 1920), fps=30)
