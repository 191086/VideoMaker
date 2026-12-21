"""视频策划（PRD §5.2.2）的字段与规范化（纯逻辑，无 I/O）。

LLM 的输出与用户在工作台里的编辑都经过 normalize_plan：字段齐全、类型正确、长度受限，
下游（脚本生成的提示词、前端展示）不必再对缺字段做防御。历史项目里只有旧字段的策划
读到时也会在这里补齐。
"""

from __future__ import annotations

from typing import Literal, get_args

PlanSection = Literal[
    "title", "core_points", "narrative_logic", "outline", "visual_suggestions", "hook"
]
PLAN_SECTIONS: tuple[str, ...] = get_args(PlanSection)

PLAN_SECTION_LABELS: dict[str, str] = {
    "title": "视频标题",
    "core_points": "核心观点",
    "narrative_logic": "讲解逻辑",
    "outline": "视频结构",
    "visual_suggestions": "关键视觉演示建议",
    "hook": "开场钩子",
}

MIN_TARGET_DURATION = 10
MAX_TARGET_DURATION = 600
DEFAULT_TARGET_DURATION = 60
MAX_LIST_ITEMS = 8
MAX_OUTLINE_ITEMS = 12

# 各类转场的默认时长（秒）：脚本只给出转场方式，写进 Scene DSL 时按它补上时长。
TRANSITION_SECONDS: dict[str, float] = {"fade": 0.4, "slide": 0.5, "wipe": 0.5}


def _text(value: object, limit: int) -> str:
    """单行文本：压掉多余空白。"""
    return " ".join(value.split())[:limit] if isinstance(value, str) else ""


def _paragraph(value: object, limit: int) -> str:
    """多行文本：保留换行与段落，只去掉行首尾空白与连续空行。"""
    if not isinstance(value, str):
        return ""
    lines = [line.strip() for line in value.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    result: list[str] = []
    for line in lines:
        if not line and (not result or not result[-1]):
            continue
        result.append(line)
    while result and not result[-1]:
        result.pop()
    return "\n".join(result)[:limit]


def _text_list(value: object, *, limit: int, item_limit: int) -> list[str]:
    """字符串数组：丢掉空项与重复项，每项压成一行。"""
    items: list[str] = []
    for raw in value if isinstance(value, list) else []:
        if isinstance(raw, dict):
            # 容忍模型输出 [{"point": "..."}] 这类对象形态。
            raw = raw.get("point") or raw.get("text") or raw.get("suggestion")
        item = _text(raw, item_limit)
        if item and item not in items:
            items.append(item)
        if len(items) >= limit:
            break
    return items


def _target_duration(value: object) -> int:
    try:
        duration = int(float(value))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return DEFAULT_TARGET_DURATION
    return min(MAX_TARGET_DURATION, max(MIN_TARGET_DURATION, duration))


def normalize_plan(plan: dict | None, *, target_duration: int | None = None) -> dict:
    """补齐并清洗策划的全部字段。target_duration 给了就以它为准（调用方指定的目标时长）。"""
    data = plan if isinstance(plan, dict) else {}
    outline: list[dict[str, str]] = []
    for raw in data.get("outline") if isinstance(data.get("outline"), list) else []:
        if isinstance(raw, dict):
            title, goal = raw.get("title"), raw.get("goal")
        else:
            # 容忍「第一部分：为什么需要 GAE？」这样的纯字符串条目。
            title, goal = raw, ""
        title = _text(title, 120)
        if title:
            outline.append({"title": title, "goal": _text(goal, 400)})
        if len(outline) >= MAX_OUTLINE_ITEMS:
            break
    return {
        "title": _text(data.get("title"), 120),
        "core_points": _text_list(data.get("core_points"), limit=MAX_LIST_ITEMS, item_limit=200),
        "narrative_logic": _paragraph(data.get("narrative_logic"), 2000),
        "outline": outline,
        "target_duration": (
            _target_duration(target_duration)
            if target_duration is not None
            else _target_duration(data.get("target_duration"))
        ),
        "visual_suggestions": _text_list(
            data.get("visual_suggestions"), limit=MAX_LIST_ITEMS, item_limit=200
        ),
        "hook": _paragraph(data.get("hook"), 500),
    }


def apply_transition(scene: dict, transition: str | None) -> dict:
    """把镜头的转场方式写进场景 DSL。

    时长沿用场景里已有的值（用户调过的不会被改掉），没有就取该转场的默认时长；
    没有转场（none）就没有时长。
    """
    if not transition:
        return scene
    current = scene.get("transition") if isinstance(scene.get("transition"), dict) else {}
    try:
        duration = float(current.get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0.0
    if transition == "none":
        duration = 0.0
    else:
        duration = duration if duration > 0 else TRANSITION_SECONDS.get(transition, 0.0)
    return {
        **scene,
        "transition": {"type": transition, "duration": duration},
    }
