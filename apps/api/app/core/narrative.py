"""叙事节拍模板（PRD 第三阶段）：谜题型 / 推导型 / 对比型。

内容模板管「讲什么」，叙事节拍管「如何揭示」。

与内容模板（§6，Project.template_key）正交：一条视频可以「讲 NMS（内容模板：算法流程）」
而用「谜题型」揭示（先演示一个反直觉的检测结果，再解释为什么）。节拍决定导演的策划
outline 与脚本镜头如何组织揭示的顺序与张力。payload.narrative 带节拍说明进策划与
脚本提示词；Mock 导演同样遵循（测试据此断言节拍生效）。
"""

from __future__ import annotations

from dataclasses import dataclass

MAX_PATTERN_KEY = 64


@dataclass(frozen=True)
class NarrativePattern:
    """一种揭示方式：节拍序列描述各段承担的叙事功能与张力安排。"""

    key: str
    label: str
    use: str
    beats: tuple[str, ...]


NARRATIVE_PATTERNS: dict[str, NarrativePattern] = {
    "puzzle": NarrativePattern(
        key="puzzle",
        label="谜题型",
        use="结论反直觉 / 现象需要解释的内容：先抛谜题留住观众，再揭示答案",
        beats=(
            "谜题：用反直觉的现象、结果或问题开场，不剧透答案（这一段要制造张力）",
            "线索：铺陈观众会自然想到的「直觉做法」，并演示它为什么不够好",
            "反转：给出关键洞察——谜题的答案在这里揭晓，是全片的高光段",
            "原理：把洞察落到公式 / 机制上，解释为什么它成立",
            "收束：一句话总结，回扣开场的谜题",
        ),
    ),
    "derivation": NarrativePattern(
        key="derivation",
        label="推导型",
        use="公式 / 定理类内容：跟随推导的节奏逐步建立理解",
        beats=(
            "起点：用直观问题或具体例子引出要推导的对象",
            "第一步：写出最简形式并解释每个符号的含义",
            "展开：每一步只引入一个新概念，逐步推到完整形式",
            "结论：回到起点的问题，用推导结果回答它",
            "边界：说明适用条件与常见误用",
        ),
    ),
    "comparison": NarrativePattern(
        key="comparison",
        label="对比型",
        use="方法 / 模型 / 参数取舍类内容：并排对比承载解释",
        beats=(
            "并排：两个对象在同一画面里同时出现，先给整体印象",
            "差异聚焦：镜头收敛到关键差异点，讲清它们在同一个问题上做了不同选择",
            "代价：各自的优劣与代价，用量化结果或直觉解释",
            "适用边界：什么场景选什么，给出决策依据",
            "收束：回顾对比表 / 决策依据",
        ),
    ),
}


def resolve_pattern(key: str | None) -> NarrativePattern | None:
    """key → 节拍模板；未知或空返回 None（不限节拍，由导演自由组织）。"""
    if not key:
        return None
    return NARRATIVE_PATTERNS.get(key[:MAX_PATTERN_KEY])


def narrative_payload(pattern: NarrativePattern) -> dict:
    """进 payload.narrative 的说明：节拍序列按顺序给导演，要求 outline / 镜头对齐。"""
    return {
        "key": pattern.key,
        "label": pattern.label,
        "use": pattern.use,
        "beats": list(pattern.beats),
    }


def narrative_reference() -> str:
    """给前端 / 提示词的节拍模板目录。"""
    lines = ["## 叙事节拍模板（如何揭示）"]
    for pattern in NARRATIVE_PATTERNS.values():
        lines.append(f"- {pattern.label}（narrative_pattern={pattern.key}）：{pattern.use}。")
    return "\n".join(lines)
