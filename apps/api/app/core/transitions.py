"""场景之间的转场：导出拼接时的 xfade / acrossfade 滤镜图（纯逻辑，不执行 FFmpeg）。

转场落在「进入的那一镜」上：第 k 镜的 scene.transition 描述它怎样从第 k-1 镜进入，
第一镜则是从黑场进入。
分镜片段本身不带转场（它们按内容哈希缓存），转场只在拼接时合成：改一处转场不必重渲任何一镜。
画面用 xfade、声音用 acrossfade 做同样时长的叠化，两边时长一致，音画不会错位。
"""

from __future__ import annotations

from dataclasses import dataclass

from app.core.plan import TRANSITION_SECONDS

# FFmpeg xfade 的转场名。slide / wipe 的方向与预览的入场动效一致（packages/animation 的
# transitions.tsx）：新画面从右侧滑入（slideleft）；新画面从右侧揭开、揭开线向左移动（wipeleft）。
# 方向以实际渲染为准，改这里要同步预览。
XFADDE_TRANSITIONS = {"fade": "fade", "slide": "slideleft", "wipe": "wipeleft"}

# 不足这个时长的转场按硬切处理（不到两三帧的叠化在成片里只会像掉帧）。
MIN_TRANSITION_SECONDS = 0.05


@dataclass(frozen=True)
class Transition:
    """一处实际生效的转场：kind 是 xfade 的转场名，seconds 是叠化时长。"""

    kind: str
    seconds: float


def planned_transition(scene: dict | None) -> Transition | None:
    """场景的入场转场（未考虑镜头长度）；没有转场（none / 缺省）时返回 None。

    给了转场方式但没给时长（或时长为 0）时取该方式的默认时长，与写进场景时的口径一致。
    """
    spec = (scene or {}).get("transition")
    if not isinstance(spec, dict):
        return None
    style = str(spec.get("type") or "none")
    kind = XFADDE_TRANSITIONS.get(style)
    if kind is None:
        return None
    try:
        seconds = float(spec.get("duration") or 0)
    except (TypeError, ValueError):
        seconds = 0.0
    return Transition(kind, seconds if seconds > 0 else TRANSITION_SECONDS[style])


def plan_transitions(lengths: list[float], scenes: list[dict | None]) -> list[Transition | None]:
    """每镜实际生效的入场转场（与 lengths / scenes 一一对应，没有的为 None）。

    叠化时长不超过相邻两镜各自长度的一半（第一镜不超过自身长度的一半），否则这一处按硬切处理。
    """
    if len(lengths) != len(scenes):
        raise ValueError("lengths 与 scenes 数量不一致")
    planned: list[Transition | None] = []
    for index, (length, scene) in enumerate(zip(lengths, scenes, strict=True)):
        transition = planned_transition(scene)
        if transition is None:
            planned.append(None)
            continue
        neighbour = lengths[index - 1] if index else length
        seconds = min(transition.seconds, length / 2, neighbour / 2)
        planned.append(
            Transition(transition.kind, seconds) if seconds >= MIN_TRANSITION_SECONDS else None
        )
    return planned


def _stamp(value: float) -> str:
    return f"{value:.6f}"


def transition_filter_graph(
    lengths: list[float],
    transitions: list[Transition | None],
    *,
    size: tuple[int, int],
    fps: int,
    sample_rate: int = 48000,
) -> tuple[str, float]:
    """生成拼接滤镜图，返回（滤镜图，成片总时长）。至少有一处转场时才调用，否则用普通 concat。

    所有输入先统一尺寸、帧率、像素格式与时间基（xfade 要求两路输入在这些量上完全一致）；
    每段 xfade / concat 的输出再过同一个 fps，下一段才能接着用。
    """
    if len(lengths) != len(transitions) or not lengths:
        raise ValueError("lengths 与 transitions 数量不一致")
    if not any(transitions):
        raise ValueError("没有转场时不需要滤镜图")
    width, height = size
    chains: list[str] = []
    # 每条链路末尾的 fps 同时设定帧率与时间基：xfade 要求两路输入的帧率是确定的常数且时间基一致，
    # 而 setpts 之后帧率信息会被清掉，settb 也补不回来。所有链路（含黑场、xfade 与 concat 的输出）
    # 都过同一个 fps，彼此就能直接相接。
    for index, length in enumerate(lengths):
        chains.append(
            f"[{index}:v]trim=duration={_stamp(length)},setpts=PTS-STARTPTS,"
            f"scale={width}:{height},format=yuv420p,fps={fps}[v{index}]"
        )
        chains.append(
            f"[{index}:a]aformat=sample_rates={sample_rate}:channel_layouts=stereo,"
            f"asetpts=PTS-STARTPTS[a{index}]"
        )

    video, audio = "v0", "a0"
    total = lengths[0]
    if transitions[0] is not None:
        # 第一镜从黑场进入：黑场片段的长度正好是叠化时长，整段都用掉，成片不多出时间。
        lead = transitions[0].seconds
        chains.append(
            f"color=c=black:s={width}x{height}:r={fps}:d={_stamp(lead)},format=yuv420p,"
            f"setpts=PTS-STARTPTS,fps={fps}[lead_v]"
        )
        chains.append(
            f"anullsrc=channel_layout=stereo:sample_rate={sample_rate},"
            f"atrim=duration={_stamp(lead)},asetpts=PTS-STARTPTS[lead_a]"
        )
        chains.append(
            f"[lead_v][{video}]xfade=transition={transitions[0].kind}:"
            f"duration={_stamp(lead)}:offset=0,fps={fps}[x_v0]"
        )
        chains.append(f"[lead_a][{audio}]acrossfade=d={_stamp(lead)}[x_a0]")
        video, audio = "x_v0", "x_a0"

    for index in range(1, len(lengths)):
        transition = transitions[index]
        out_v, out_a = f"x_v{index}", f"x_a{index}"
        if transition is None:
            chains.append(f"[{video}][v{index}]concat=n=2:v=1:a=0,fps={fps}[{out_v}]")
            chains.append(f"[{audio}][a{index}]concat=n=2:v=0:a=1[{out_a}]")
            total += lengths[index]
        else:
            # 上一镜的末尾 seconds 与这一镜的开头 seconds 重叠：offset = 已累计时长 - 叠化时长。
            chains.append(
                f"[{video}][v{index}]xfade=transition={transition.kind}:"
                f"duration={_stamp(transition.seconds)}:"
                f"offset={_stamp(total - transition.seconds)},fps={fps}[{out_v}]"
            )
            chains.append(f"[{audio}][a{index}]acrossfade=d={_stamp(transition.seconds)}[{out_a}]")
            total += lengths[index] - transition.seconds
        video, audio = out_v, out_a

    chains.append(f"[{video}]null[out_v]")
    chains.append(f"[{audio}]anull[out_a]")
    return ";\n".join(chains), total
