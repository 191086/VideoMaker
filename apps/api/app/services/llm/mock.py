"""Mock LLM：无需 API key 即可跑通「策划 → 脚本 → 分镜 → 渲染」全链路，也用于单元测试。

输出是确定性的，且刻意覆盖多种组件与动画类型，便于验证渲染链路。
"""

from __future__ import annotations

import copy
import re
from collections.abc import Sequence

from app.core.tokens import design_tokens

# 画布尺寸取自设计令牌；背景用令牌名，渲染时按项目配色解析。
CANVAS = {**design_tokens()["canvas"], "background": "background"}

_CURVE_POINTS = [
    {"x": -5, "y": 15.4},
    {"x": -4, "y": 10.0},
    {"x": -3, "y": 5.8},
    {"x": -2, "y": 2.8},
    {"x": -1, "y": 1.0},
    {"x": 0, "y": 0.4},
    {"x": 1, "y": 1.0},
    {"x": 2, "y": 2.8},
    {"x": 3, "y": 5.8},
    {"x": 4, "y": 10.0},
    {"x": 5, "y": 15.4},
]


def _scale(animations: list[dict], factor: float) -> list[dict]:
    out: list[dict] = []
    for anim in animations:
        anim = copy.deepcopy(anim)
        anim["start"] = round(anim["start"] * factor, 2)
        anim["end"] = round(anim["end"] * factor, 2)
        for step in anim.get("steps", []):
            step["time"] = round(step["time"] * factor, 2)
        out.append(anim)
    return out


def _layout_hero(shot: dict, factor: float) -> dict:
    return {
        "scene_id": shot["id"],
        "title": shot["title"],
        "duration": shot["duration"],
        "canvas": dict(CANVAS),
        "layout": {
            "archetype": "hero_statement",
            "slots": {
                "kicker": "核心结论",
                "headline": "梯度下降的本质，是沿损失曲面往低处走",
                "sub": "每一步都沿着负梯度方向更新参数，直到损失不再明显下降。",
            },
        },
        "elements": [],
        "animations": _scale(
            [
                {
                    "type": "fade_in",
                    "target": "title",
                    "start": 0,
                    "end": 0.5,
                    "easing": "ease_out",
                },
                {
                    "type": "fade_in",
                    "target": "headline",
                    "start": 0.2,
                    "end": 1.0,
                    "at": "word:梯度",
                    "easing": "ease_out",
                },
                {
                    "type": "fade_in",
                    "target": "sub",
                    "start": 0.8,
                    "end": 1.6,
                    "easing": "ease_out",
                },
            ],
            factor,
        ),
        "transition": {"type": "fade", "duration": 0.4},
        "narration_ref": shot["id"],
    }


def _layout_curve(shot: dict, factor: float) -> dict:
    return {
        "scene_id": shot["id"],
        "title": shot["title"],
        "duration": shot["duration"],
        "canvas": dict(CANVAS),
        "layout": {
            "archetype": "curve_annotation",
            "slots": {
                "title": shot["title"],
                "chart": {
                    "points": copy.deepcopy(_CURVE_POINTS),
                    "xMin": -5,
                    "xMax": 5,
                    "yMin": 0,
                    "yMax": 16,
                    "xLabel": "θ",
                    "yLabel": "J(θ)",
                },
                "annotation": {"at": {"x": 0, "y": 0.4}, "text": "卡住了？"},
                "formula": r"\theta \leftarrow \theta - \eta \,\nabla J(\theta)",
                "caption": "学习率太大，会在谷底来回震荡",
            },
        },
        "elements": [],
        "animations": _scale(
            [
                {
                    "type": "fade_in",
                    "target": "title",
                    "start": 0,
                    "end": 0.5,
                    "easing": "ease_out",
                },
                {"type": "draw", "target": "axes", "start": 0.3, "end": 1.0, "easing": "ease_out"},
                {
                    "type": "draw",
                    "target": "curve",
                    "start": 0.8,
                    "end": 2.4,
                    "easing": "ease_in_out",
                },
                {
                    "type": "fade_in",
                    "target": "annotation",
                    "start": 2.6,
                    "end": 3.2,
                    "easing": "ease_out",
                },
                {
                    "type": "draw",
                    "target": "annotation_arrow",
                    "start": 3.0,
                    "end": 3.5,
                    "easing": "ease_out",
                },
            ],
            factor,
        ),
        "transition": {"type": "fade", "duration": 0.4},
        "narration_ref": shot["id"],
    }


def _layout_bar(shot: dict, factor: float) -> dict:
    return {
        "scene_id": shot["id"],
        "title": shot["title"],
        "duration": shot["duration"],
        "canvas": dict(CANVAS),
        "layout": {
            "archetype": "bar_comparison",
            "slots": {
                "title": shot["title"],
                "chart": {
                    "data": [3.2, 2.1, 1.4, 0.9, 0.6],
                    "labels": ["SGD", "Momentum", "RMSProp", "Adam", "AdamW"],
                },
                "annotation": {"index": 0, "text": "小批量噪声大"},
                "formula": r"\theta \leftarrow \theta - \eta \,\nabla J(\theta)",
                "caption": "不同优化器的收敛速度对比",
            },
        },
        "elements": [],
        "animations": _scale(
            [
                {
                    "type": "fade_in",
                    "target": "title",
                    "start": 0,
                    "end": 0.5,
                    "easing": "ease_out",
                },
                {
                    "type": "draw",
                    "target": "chart",
                    "start": 0.4,
                    "end": 2.2,
                    "easing": "ease_out",
                },
                {
                    "type": "fade_in",
                    "target": "annotation",
                    "start": 2.4,
                    "end": 3.0,
                    "easing": "ease_out",
                },
                {
                    "type": "draw",
                    "target": "annotation_arrow",
                    "start": 2.8,
                    "end": 3.3,
                    "easing": "ease_out",
                },
            ],
            factor,
        ),
        "transition": {"type": "fade", "duration": 0.4},
        "narration_ref": shot["id"],
    }


def _layout_pipeline(shot: dict, factor: float) -> dict:
    return {
        "scene_id": shot["id"],
        "title": shot["title"],
        "duration": shot["duration"],
        "canvas": dict(CANVAS),
        "layout": {
            "archetype": "pipeline",
            "slots": {
                "title": shot["title"],
                "steps": [
                    {"label": "计算梯度", "detail": "∇J(θ)"},
                    {"label": "更新参数", "detail": "θ ← θ − η∇J(θ)"},
                    {"label": "判断收敛", "detail": "否则继续迭代"},
                ],
                "note": "每一轮都重复同样的三步，直到损失不再明显下降。",
            },
        },
        "elements": [],
        "animations": _scale(
            [
                {
                    "type": "fade_in",
                    "target": "title",
                    "start": 0,
                    "end": 0.5,
                    "easing": "ease_out",
                },
                {"type": "draw", "target": "flow", "start": 0.4, "end": 3.0, "easing": "linear"},
                {
                    "type": "fade_in",
                    "target": "note",
                    "start": 2.8,
                    "end": 3.6,
                    "easing": "ease_out",
                },
            ],
            factor,
        ),
        "transition": {"type": "fade", "duration": 0.4},
        "narration_ref": shot["id"],
    }


def _layout_token(shot: dict, factor: float) -> dict:
    return {
        "scene_id": shot["id"],
        "title": shot["title"],
        "duration": shot["duration"],
        "canvas": dict(CANVAS),
        "layout": {
            "archetype": "token_attention",
            "slots": {
                "title": shot["title"],
                "tokens": [
                    {"text": "梯度", "weight": 0.9},
                    {"text": "学习率", "weight": 0.7},
                    {"text": "损失", "weight": 0.5},
                    {"text": "参数", "weight": 0.4},
                ],
                "focus": 0,
                "note": "注意力权重决定每个 token 对更新方向的贡献。",
            },
        },
        "elements": [],
        "animations": _scale(
            [
                {
                    "type": "fade_in",
                    "target": "title",
                    "start": 0,
                    "end": 0.5,
                    "easing": "ease_out",
                },
                {
                    "type": "draw",
                    "target": "token_1",
                    "start": 0.4,
                    "end": 0.8,
                    "easing": "ease_out",
                },
                {
                    "type": "draw",
                    "target": "token_2",
                    "start": 0.5,
                    "end": 0.9,
                    "easing": "ease_out",
                },
                {
                    "type": "draw",
                    "target": "attn_2",
                    "start": 1.5,
                    "end": 2.1,
                    "easing": "ease_in_out",
                },
                {
                    "type": "fade_in",
                    "target": "focus",
                    "start": 1.4,
                    "end": 1.9,
                    "easing": "ease_out",
                },
            ],
            factor,
        ),
        "transition": {"type": "fade", "duration": 0.4},
        "narration_ref": shot["id"],
    }


def _scene_manim(shot: dict, factor: float) -> dict:
    """Manim 模板片段：video 元素带 manim，由服务端渲染后回填 src（不需要自己找视频地址）。"""
    return {
        "scene_id": shot["id"],
        "title": shot["title"],
        "duration": shot["duration"],
        "canvas": dict(CANVAS),
        "elements": [
            {
                "id": "title",
                "type": "text",
                "props": {
                    "x": 80,
                    "y": 220,
                    "width": 920,
                    "height": 90,
                    "text": shot["title"],
                    "fontSize": "title",
                    "fontWeight": "bold",
                    "align": "center",
                    "valign": "middle",
                    "color": "text",
                },
            },
            {
                # 16:9 的片段框：视频在画面最底层，标题与公式叠在它上方 / 下方。
                "id": "clip",
                "type": "video",
                "props": {
                    "x": 100,
                    "y": 380,
                    "width": 880,
                    "height": 495,
                    "manim": {
                        "template": "gradient_descent",
                        "params": {"learning_rate": 0.12, "steps": 6},
                    },
                },
            },
            {
                "id": "formula",
                "type": "formula",
                "props": {
                    "x": 80,
                    "y": 940,
                    "width": 920,
                    "height": 110,
                    "text": r"\theta_{t+1} = \theta_t - \eta\,\nabla J(\theta_t)",
                    "fontSize": "formula",
                    "align": "center",
                    "valign": "middle",
                },
            },
            {
                "id": "caption",
                "type": "text",
                "props": {
                    "x": 80,
                    "y": 1090,
                    "width": 920,
                    "height": 80,
                    "text": "每一步都沿着负梯度方向更新参数",
                    "fontSize": "body",
                    "align": "center",
                    "valign": "middle",
                    "color": "muted",
                },
            },
        ],
        "animations": _scale(
            [
                {
                    "type": "fade_in",
                    "target": "title",
                    "start": 0,
                    "end": 0.5,
                    "easing": "ease_out",
                },
                {
                    "type": "fade_in",
                    "target": "formula",
                    "start": 1.0,
                    "end": 1.6,
                    "easing": "ease_out",
                },
                {
                    "type": "fade_in",
                    "target": "caption",
                    "start": 3.0,
                    "end": 3.6,
                    "easing": "ease_out",
                },
            ],
            factor,
        ),
        "transition": {"type": "fade", "duration": 0.4},
        "narration_ref": shot["id"],
    }


def build_mock_scene(shot: dict, index: int, components: Sequence[str] = ()) -> dict:
    """分镜提示用到 video / manim 时给出 Manim 模板片段；否则按分镜序号在五个布局原型之间轮换。"""
    factor = max(0.3, float(shot["duration"]) / 10.0)
    if any(component in ("video", "manim") for component in components):
        return _scene_manim(shot, factor)
    builder = (_layout_hero, _layout_curve, _layout_bar, _layout_pipeline, _layout_token)[index % 5]
    return builder(shot, factor)


def _mock_edit(scene: dict, instruction: str) -> dict:
    edited = copy.deepcopy(scene)
    color_map = {
        "红": "#EF4444",
        "橙": "#F59E0B",
        "绿": "#34D399",
        "蓝": "#3B82F6",
        "紫": "#A78BFA",
        "黄": "#FBBF24",
        "白": "#F9FAFB",
    }
    for word, hex_color in color_map.items():
        if word in instruction:
            for element in edited["elements"]:
                if element["type"] in ("text", "formula") and "title" in element["id"]:
                    element["props"]["color"] = hex_color
            break
    if re.search(r"删除|去掉|移除", instruction):
        target = next(
            (el for el in reversed(edited["elements"]) if el["id"] not in ("title",)), None
        )
        if target:
            edited["elements"] = [el for el in edited["elements"] if el["id"] != target["id"]]
            edited["animations"] = [a for a in edited["animations"] if a["target"] != target["id"]]
    if re.search(r"上移|向上", instruction):
        for element in edited["elements"]:
            element["props"]["y"] = element["props"].get("y", 0) - 60
            if "y1" in element["props"]:
                element["props"]["y1"] -= 60
                element["props"]["y2"] -= 60
    if re.search(r"下移|向下", instruction):
        for element in edited["elements"]:
            if element["id"] == "title":
                continue
            element["props"]["y"] = element["props"].get("y", 0) + 60
    title = next((el for el in edited["elements"] if el["id"] == "title"), None)
    if title:
        title["props"]["text"] = f"{title['props']['text']}"
    return edited


class MockLLMClient:
    provider = "mock"

    def __init__(self) -> None:
        # 评审调用计数：首次给出一个可修复的问题，复评即达标，模拟「评审 → 修改 → 复评」的收敛过程。
        # 计数跟随实例，且 _mock_edit 对评审指令不做实际改动，无法按场景内容判断是否已修改过：
        # 因此依赖 get_llm() 每次请求新建客户端，让每次 refine 都从「有问题」开始；
        # 不要跨请求复用同一个实例。
        self._critique_calls = 0

    def _mock_critique(self) -> dict:
        self._critique_calls += 1
        if self._critique_calls > 1:
            return {"score": 91, "verdict": "画面层级清晰，可读性良好。", "issues": []}
        return {
            "score": 64,
            "verdict": "主体信息完整，但补充说明偏弱。",
            "issues": [
                {
                    "severity": "major",
                    "category": "hierarchy",
                    "element_id": None,
                    "problem": "说明文字与主体内容的视觉层级不够分明",
                    "suggestion": "保持内容不变，只整理元素间距与字重",
                }
            ],
        }

    async def complete_json(
        self,
        *,
        task: str,
        system: str,
        payload: dict,
        temperature: float = 0.4,
        images: Sequence[bytes] | None = None,
    ) -> dict:
        if task == "plan":
            topic = str(payload.get("topic", "算法主题"))
            return {
                "title": f"{topic}：一个视频讲清楚",
                "core_points": [
                    f"{topic}要解决的核心问题是什么",
                    "关键公式与直觉解释",
                    f"一步步演示{topic}的执行过程",
                    "常见问题与调参建议",
                ],
                "outline": [
                    {"title": "问题引入", "goal": "用一个具体例子说明为什么需要该算法"},
                    {"title": "核心原理", "goal": "解释公式与直觉"},
                    {"title": "过程演示", "goal": "动画展示每一步的参数变化"},
                    {"title": "小结", "goal": "总结要点并给出实践建议"},
                ],
                "target_duration": int(payload.get("target_duration", 60)),
            }

        if task == "script":
            topic = str(payload.get("topic", "算法主题"))
            plan = payload.get("plan") or {}
            target = int(payload.get("target_duration", 60))
            shots = [
                (
                    "问题引入",
                    f"为什么我们需要{topic}？先看一个直观的例子。",
                    "标题 + 核心问题文本",
                    8,
                    ["text"],
                ),
                (
                    "核心原理",
                    f"{topic}的核心可以用一个简洁的公式来表达。",
                    "公式 + 坐标系",
                    10,
                    ["formula", "coordinate_system"],
                ),
                (
                    "过程演示",
                    "跟随动画，看看参数是如何一步步逼近最优解的。",
                    "梯度下降的 Manim 动画片段 + 更新公式",
                    12,
                    ["video", "manim", "formula"],
                ),
                (
                    "迭代流程",
                    "每一次迭代都遵循同样的流程，直到满足停止条件。",
                    "流程图",
                    10,
                    ["flowchart"],
                ),
                (
                    "效果观察",
                    "随着迭代进行，损失持续下降并逐渐收敛。",
                    "柱状图 + 矩阵",
                    10,
                    ["bar_chart", "matrix"],
                ),
                (
                    "小结",
                    f"掌握{topic}的关键是理解更新方向与步长的权衡。",
                    "总结文本",
                    max(6, target - 50),
                    ["text"],
                ),
            ]
            return {
                "title": plan.get("title", topic),
                "shots": [
                    {
                        "title": title,
                        "narration": narration,
                        "visual": visual,
                        "duration": duration,
                        "components": components,
                    }
                    for title, narration, visual, duration, components in shots
                ],
            }

        if task == "scene":
            shot = dict(payload["shot"])
            return build_mock_scene(
                shot,
                int(payload.get("index", 0)),
                [str(c) for c in payload.get("components_hint") or []],
            )

        if task == "edit":
            return _mock_edit(payload["scene"], str(payload.get("instruction", "")))

        if task == "critique":
            return self._mock_critique()

        raise ValueError(f"Mock LLM 不支持的任务：{task}")
