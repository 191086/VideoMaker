"""Mock LLM：无需 API key 即可跑通「策划 → 脚本 → 分镜 → 渲染」全链路，也用于单元测试。

输出是确定性的，且刻意覆盖多种组件与动画类型，便于验证渲染链路。
"""

from __future__ import annotations

import copy
import re

CANVAS = {"width": 1080, "height": 1920, "background": "#101827"}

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
# 曲线盒：x∈[-5,5] → [120, 960]，y∈[0,16] → [1220, 400]
_POINT_STOPS = [
    (4.0, 858, 689),
    (2.0, 690, 1058),
    (0.5, 564, 1174),
    (0.0, 522, 1181),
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


def _curve_scene(shot: dict, factor: float) -> dict:
    animations = [
        {"type": "fade_in", "target": "title", "start": 0, "end": 0.5, "easing": "ease_out"},
        {"type": "draw", "target": "axes", "start": 0.3, "end": 1.0, "easing": "ease_out"},
        {"type": "draw", "target": "curve", "start": 0.8, "end": 2.2, "easing": "ease_in_out"},
        {"type": "fade_in", "target": "point", "start": 2.0, "end": 2.5, "easing": "ease_out"},
        {
            "type": "move",
            "target": "point",
            "start": 2.5,
            "end": 3.8,
            "to": {"x": 690, "y": 1058},
            "easing": "ease_in_out",
        },
        {
            "type": "move",
            "target": "point",
            "start": 3.8,
            "end": 5.1,
            "to": {"x": 564, "y": 1174},
            "easing": "ease_in_out",
        },
        {
            "type": "move",
            "target": "point",
            "start": 5.1,
            "end": 6.4,
            "to": {"x": 522, "y": 1181},
            "easing": "ease_in_out",
        },
        {"type": "fade_in", "target": "formula", "start": 1.2, "end": 2.0, "easing": "ease_out"},
        {"type": "fade_in", "target": "theta", "start": 2.0, "end": 2.6, "easing": "ease_out"},
        {
            "type": "text_change",
            "target": "theta",
            "start": 2.5,
            "end": 6.4,
            "easing": "linear",
            "steps": [
                {"time": 2.5, "text": "θ₀ = 4.0"},
                {"time": 3.8, "text": "θ₁ = 2.0"},
                {"time": 5.1, "text": "θ₂ = 0.5"},
                {"time": 6.4, "text": "θ₃ ≈ 0.0  → 收敛"},
            ],
        },
        {"type": "highlight", "target": "point", "start": 6.4, "end": 7.4, "easing": "ease_in_out"},
    ]
    x0, y0 = _POINT_STOPS[0][1], _POINT_STOPS[0][2]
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
                    "fontSize": 56,
                    "fontWeight": "bold",
                },
            },
            {
                "id": "axes",
                "type": "coordinate_system",
                "props": {
                    "x": 120,
                    "y": 400,
                    "width": 840,
                    "height": 820,
                    "xMin": -5,
                    "xMax": 5,
                    "yMin": 0,
                    "yMax": 16,
                    "xLabel": "θ",
                    "yLabel": "J(θ)",
                },
            },
            {
                "id": "curve",
                "type": "function_curve",
                "props": {
                    "x": 120,
                    "y": 400,
                    "width": 840,
                    "height": 820,
                    "xMin": -5,
                    "xMax": 5,
                    "yMin": 0,
                    "yMax": 16,
                    "points": copy.deepcopy(_CURVE_POINTS),
                    "smooth": True,
                    "areaFill": True,
                    "stroke": "#34D399",
                },
            },
            {
                "id": "point",
                "type": "shape",
                "props": {
                    "x": x0,
                    "y": y0,
                    "width": 36,
                    "height": 36,
                    "shape": "circle",
                    "fill": "#F59E0B",
                    "stroke": "#FBBF24",
                    "strokeWidth": 3,
                },
            },
            {
                "id": "formula",
                "type": "formula",
                "props": {
                    "x": 80,
                    "y": 1300,
                    "width": 920,
                    "height": 90,
                    "text": "θ ← θ − η · ∇J(θ)",
                    "fontSize": 56,
                },
            },
            {
                "id": "theta",
                "type": "formula",
                "props": {
                    "x": 80,
                    "y": 1400,
                    "width": 920,
                    "height": 70,
                    "text": "θ₀ = 4.0",
                    "fontSize": 48,
                    "color": "#34D399",
                },
            },
        ],
        "animations": _scale(animations, factor),
        "transition": {"type": "fade", "duration": 0.4},
        "narration_ref": shot["id"],
    }


def _flowchart_scene(shot: dict, factor: float) -> dict:
    animations = [
        {"type": "fade_in", "target": "title", "start": 0, "end": 0.5, "easing": "ease_out"},
        {"type": "draw", "target": "flow", "start": 0.5, "end": 3.0, "easing": "linear"},
        {"type": "fade_in", "target": "step_text", "start": 1.0, "end": 1.6, "easing": "ease_out"},
        {
            "type": "text_change",
            "target": "step_text",
            "start": 1.0,
            "end": 5.5,
            "easing": "linear",
            "steps": [
                {"time": 1.0, "text": "① 计算当前点的梯度 ∇J(θ)"},
                {"time": 2.2, "text": "② 沿梯度反方向更新参数"},
                {"time": 3.4, "text": "③ 判断是否收敛，否则继续迭代"},
                {"time": 4.6, "text": "循环执行，直到损失不再明显下降"},
            ],
        },
        {"type": "fade_in", "target": "formula", "start": 3.0, "end": 3.8, "easing": "ease_out"},
    ]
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
                    "fontSize": 56,
                    "fontWeight": "bold",
                },
            },
            {
                "id": "flow",
                "type": "flowchart",
                "props": {
                    "x": 80,
                    "y": 400,
                    "width": 920,
                    "height": 620,
                    "stroke": "#60A5FA",
                    "nodes": [
                        {
                            "id": "grad",
                            "label": "计算梯度 ∇J(θ)",
                            "x": 260,
                            "y": 20,
                            "width": 400,
                            "height": 110,
                        },
                        {
                            "id": "update",
                            "label": "更新参数 θ ← θ − η∇J(θ)",
                            "x": 260,
                            "y": 230,
                            "width": 400,
                            "height": 110,
                        },
                        {
                            "id": "check",
                            "label": "判断是否收敛",
                            "x": 260,
                            "y": 440,
                            "width": 400,
                            "height": 110,
                        },
                    ],
                    "edges": [
                        {"from": "grad", "to": "update"},
                        {"from": "update", "to": "check"},
                        {"from": "check", "to": "grad", "label": "未收敛"},
                    ],
                },
            },
            {
                "id": "step_text",
                "type": "text",
                "props": {
                    "x": 80,
                    "y": 1120,
                    "width": 920,
                    "height": 80,
                    "text": "① 计算当前点的梯度 ∇J(θ)",
                    "fontSize": 44,
                    "color": "#E5E7EB",
                },
            },
            {
                "id": "formula",
                "type": "formula",
                "props": {
                    "x": 80,
                    "y": 1300,
                    "width": 920,
                    "height": 90,
                    "text": "θₜ₊₁ = θₜ − η · ∇J(θₜ)",
                    "fontSize": 56,
                },
            },
        ],
        "animations": _scale(animations, factor),
        "transition": {"type": "fade", "duration": 0.4},
        "narration_ref": shot["id"],
    }


def _chart_scene(shot: dict, factor: float) -> dict:
    animations = [
        {"type": "fade_in", "target": "title", "start": 0, "end": 0.5, "easing": "ease_out"},
        {"type": "draw", "target": "loss_chart", "start": 0.5, "end": 2.5, "easing": "ease_out"},
        {"type": "fade_in", "target": "caption", "start": 2.2, "end": 3.0, "easing": "ease_out"},
        {"type": "fade_in", "target": "matrix", "start": 3.0, "end": 3.8, "easing": "ease_out"},
        {"type": "fade_in", "target": "lr_text", "start": 3.8, "end": 4.6, "easing": "ease_out"},
    ]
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
                    "fontSize": 56,
                    "fontWeight": "bold",
                },
            },
            {
                "id": "loss_chart",
                "type": "bar_chart",
                "props": {
                    "x": 100,
                    "y": 380,
                    "width": 880,
                    "height": 560,
                    "data": [3.2, 2.1, 1.4, 0.9, 0.6, 0.4],
                    "labels": ["0", "1", "2", "3", "4", "5"],
                    "fill": "#60A5FA",
                },
            },
            {
                "id": "caption",
                "type": "text",
                "props": {
                    "x": 100,
                    "y": 980,
                    "width": 880,
                    "height": 60,
                    "text": "损失随迭代次数下降",
                    "fontSize": 40,
                    "color": "#94A3B8",
                },
            },
            {
                "id": "matrix",
                "type": "matrix",
                "props": {
                    "x": 320,
                    "y": 1080,
                    "width": 440,
                    "height": 260,
                    "values": [[0.9, 0.1], [0.2, 0.8]],
                    "label": "参数矩阵 W",
                },
            },
            {
                "id": "lr_text",
                "type": "formula",
                "props": {
                    "x": 80,
                    "y": 1400,
                    "width": 920,
                    "height": 70,
                    "text": "η = 0.01（学习率）",
                    "fontSize": 44,
                },
            },
        ],
        "animations": _scale(animations, factor),
        "transition": {"type": "fade", "duration": 0.4},
        "narration_ref": shot["id"],
    }


def build_mock_scene(shot: dict, index: int) -> dict:
    """按分镜序号在三类场景之间轮换。"""
    factor = max(0.3, float(shot["duration"]) / 10.0)
    builder = (_curve_scene, _flowchart_scene, _chart_scene)[index % 3]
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

    async def complete_json(
        self,
        *,
        task: str,
        system: str,
        payload: dict,
        temperature: float = 0.4,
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
                    "函数曲线 + 移动的点",
                    12,
                    ["function_curve", "shape", "coordinate_system"],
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
            return build_mock_scene(shot, int(payload.get("index", 0)))

        if task == "edit":
            return _mock_edit(payload["scene"], str(payload.get("instruction", "")))

        raise ValueError(f"Mock LLM 不支持的任务：{task}")
