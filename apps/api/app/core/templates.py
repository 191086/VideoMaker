"""内容模板（PRD §6）：描述一条视频「讲什么」的大纲骨架，内置七种 + 开场钩子（Hook）。

模板决定策划 outline 的段落结构（给导演的 payload 带上它，outline 按结构组织）；
面向短视频的模板都带 Hook 结构：前 3 秒抛出问题、结论或反常识观点。用户可以修改
项目结构后另存为自定义模板（存 ContentTemplate 表，key 形如 "custom:<id>"）；
系统不强制每条视频都用同一种模板。叙事节拍模板（如何揭示）属第二阶段。
"""

from __future__ import annotations

from dataclasses import dataclass

MAX_STRUCTURE_STEPS = 8
MAX_STEP_CHARS = 20


MAX_BEAT_SECONDS = 3.0


@dataclass(frozen=True)
class ContentTemplateSpec:
    """一个内置内容模板：大纲骨架 + 开场钩子类型 + 给策划的提示 + 叙事留白节拍。

    lead_in / outro 是配音的静默节拍（PRD §5.7.4）：第一镜旁白开始前留 lead_in 秒
    让开场画面先建立（钩子型模板留得更久），末镜音频后留 outro 秒收束。配音尊重
    这些节拍——音频首尾补静默、词级时间戳整体平移，场景时长随之拉长。
    """

    key: str
    label: str
    use: str
    structure: tuple[str, ...]
    hook: str
    hint: str
    lead_in: float = 0.0
    outro: float = 0.0


CONTENT_TEMPLATES: dict[str, ContentTemplateSpec] = {
    "concept": ContentTemplateSpec(
        "concept",
        "概念科普",
        "Attention、Embedding 这类概念解释",
        ("问题引入", "概念解释", "原理", "总结"),
        "抛出问题或反常识观点",
        "先立概念再谈原理，总结一句话能带走",
        0.8,
        0.8,
    ),
    "derivation": ContentTemplateSpec(
        "derivation",
        "数学推导",
        "GAE、IoU、Loss 这类公式讲解",
        ("直观问题", "公式", "逐步推导", "结论"),
        "抛出直观问题，引人想看推导",
        "公式出现前先给画面直觉，逐步推导每步只动一处",
        0.6,
        0.6,
    ),
    "algorithm": ContentTemplateSpec(
        "algorithm",
        "算法流程",
        "NMS、K-means 这类过程演示",
        ("输入", "执行过程", "输出"),
        "抛出这个算法解决什么问题",
        "执行过程逐步演示，输出与输入对照",
        0.6,
        0.6,
    ),
    "architecture": ContentTemplateSpec(
        "architecture",
        "模型结构",
        "YOLO、Transformer 这类结构拆解",
        ("总体结构", "模块拆解", "数据流"),
        "抛出这个结构解决什么瓶颈",
        "先总后分，数据流贯穿模块之间",
        0.5,
        0.6,
    ),
    "comparison": ContentTemplateSpec(
        "comparison",
        "算法对比",
        "CNN vs ViT 这类方案对比",
        ("旧方法", "新方法", "差异", "优势"),
        "抛出旧方法的局限",
        "差异可视化优先，优势要量化",
        0.6,
        0.8,
    ),
    "code": ContentTemplateSpec(
        "code",
        "代码拆解",
        "PyTorch 这类代码讲解",
        ("代码", "执行逻辑", "Shape", "结果"),
        "抛出这段代码的运行结果反差",
        "代码与执行逻辑逐段对应，Shape 变化贯穿",
        0.5,
        0.5,
    ),
    "experiment": ContentTemplateSpec(
        "experiment",
        "实验演示",
        "模型推理这类实验过程",
        ("实验配置", "运行过程", "可视化", "结论"),
        "抛出实验要验证的猜想",
        "配置说清变量，可视化给结论背书",
        0.5,
        0.8,
    ),
}


def clamp_beat(value: float) -> float:
    """留白秒数钳在 0~3：负数没有意义，超过 3 秒的静默在短视频里是事故。"""
    return max(0.0, min(float(value), MAX_BEAT_SECONDS))


def silence_for_shot(beats: tuple[float, float], index: int, total: int) -> tuple[float, float]:
    """一个分镜的静默节拍：第一镜旁白前留白，末镜音频后收束，中间镜不留。"""
    lead_in, outro = beats
    lead = lead_in if index == 0 else 0.0
    tail = outro if index == total - 1 else 0.0
    return (clamp_beat(lead), clamp_beat(tail))


HOOK_NOTE = (
    "面向短视频的开场钩子（Hook）：第 1 个镜头的前 3 秒要抛出问题、结论或反常识观点留住观众。"
)

TEMPLATE_NOTE = (
    "payload.template 给了内容模板（讲什么的骨架）：outline 按它的结构顺序组织段落，"
    "各段的 goal 写这一段讲什么；hook 按 template.hook 的类型设计。" + HOOK_NOTE
)


def template_reference() -> str:
    """给提示词的内置模板目录（LLM 知道有哪些结构可选）。"""
    lines = ["## 内置内容模板（outline 的骨架）"]
    for spec in CONTENT_TEMPLATES.values():
        lines.append(
            f"- {spec.label}（template.key={spec.key}）：{' → '.join(spec.structure)}；"
            f"适用：{spec.use}；hook：{spec.hook}。"
        )
    return "\n".join(lines)


def is_valid_structure(structure: object) -> bool:
    """自定义模板的大纲骨架：2~8 个段落，每段 1~20 字。"""
    if not isinstance(structure, list) or not (2 <= len(structure) <= MAX_STRUCTURE_STEPS):
        return False
    return all(
        isinstance(step, str) and 0 < len(step.strip()) <= MAX_STEP_CHARS for step in structure
    )


def template_payload(template: dict | None) -> dict | None:
    """传给导演 payload 的模板说明（label / structure / hook / hint）。"""
    if not template:
        return None
    return {
        "label": str(template.get("label") or ""),
        "structure": [str(step) for step in template.get("structure") or []],
        "hook": str(template.get("hook") or ""),
        "hint": str(template.get("hint") or ""),
    }
