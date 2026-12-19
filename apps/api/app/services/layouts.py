"""布局原型：把 LLM 的内容槽位展开为带确定几何的元素。

与 packages/animation/src/layouts.ts 保持等价：服务端在 LLM 输出进入系统时物化
（并做布局 lint），客户端在渲染 layout-only 场景时展开。两侧的几何必须一致。
"""

from __future__ import annotations

import math
import re
from typing import Any

from app.schemas.issues import SceneIssue

CANVAS_WIDTH = 1080
CANVAS_HEIGHT = 1920
SAFE_LEFT = 60
SAFE_RIGHT = 60
SAFE_TOP = 140
SAFE_BOTTOM = 1480

TITLE_X, TITLE_Y, TITLE_W, TITLE_H = 80, 220, 920, 90
BODY_X, BODY_W = 80, 920

_CJK = re.compile(r"[\u2e80-\u9fff\uf900-\ufaff\uff00-\uffef\u3000-\u303f]")
_WIDE = re.compile(r"[\u2190-\u21ff\u2200-\u22ff\u27f0-\u27ff]")


def clamp(value: float, low: float, high: float) -> float:
    return min(high, max(low, value))


def measure_em(text: str) -> float:
    """与前端 measureEm 等价的字符宽度估算（用于 Python 侧 lint）。"""
    em = 0.0
    for ch in text:
        if ch == " ":
            em += 0.3
        elif _CJK.match(ch):
            em += 1.0
        elif _WIDE.match(ch):
            em += 0.8
        else:
            em += 0.55
    return em


def rect_border_point(
    cx: float, cy: float, width: float, height: float, tx: float, ty: float
) -> tuple[float, float]:
    """从矩形中心指向 (tx,ty) 的射线与矩形边框的交点（与前端 draw.tsx 等价）。"""
    dx, dy = tx - cx, ty - cy
    if dx == 0 and dy == 0:
        return cx, cy
    t_x = width / 2 / abs(dx) if dx != 0 else math.inf
    t_y = height / 2 / abs(dy) if dy != 0 else math.inf
    t = min(t_x, t_y)
    return cx + dx * t, cy + dy * t


def _text(element_id: str, props: dict[str, Any]) -> dict[str, Any]:
    return {"id": element_id, "type": "text", "props": props}


def _formula(element_id: str, props: dict[str, Any]) -> dict[str, Any]:
    return {"id": element_id, "type": "formula", "props": props}


def _shape(element_id: str, props: dict[str, Any]) -> dict[str, Any]:
    return {"id": element_id, "type": "shape", "props": props}


def _arrow(element_id: str, props: dict[str, Any]) -> dict[str, Any]:
    return {"id": element_id, "type": "arrow", "props": props}


def _flow(element_id: str, props: dict[str, Any]) -> dict[str, Any]:
    return {"id": element_id, "type": "flowchart", "props": props}


def _bar(element_id: str, props: dict[str, Any]) -> dict[str, Any]:
    return {"id": element_id, "type": "bar_chart", "props": props}


def _fade(target: str, start: float, end: float) -> dict[str, Any]:
    return {"type": "fade_in", "target": target, "start": start, "end": end, "easing": "ease_out"}


def _draw(target: str, start: float, end: float) -> dict[str, Any]:
    return {"type": "draw", "target": target, "start": start, "end": end, "easing": "ease_in_out"}


def _title(scene_title: str) -> dict[str, Any]:
    return _text(
        "title",
        {
            "x": TITLE_X,
            "y": TITLE_Y,
            "width": TITLE_W,
            "height": TITLE_H,
            "text": scene_title,
            "fontSize": 56,
            "fontWeight": "bold",
            "align": "center",
            "valign": "middle",
            "color": "#F9FAFB",
        },
    )


def _hero_statement(slots: dict[str, Any], *, scene_title: str) -> tuple[list[dict], list[dict]]:
    kicker = slots.get("kicker")
    headline = str(slots["headline"])
    sub = slots.get("sub")
    elements: list[dict] = [_title(scene_title)]
    animations: list[dict] = [_fade("title", 0, 0.4)]

    if kicker:
        elements.append(
            _text(
                "kicker",
                {
                    "x": BODY_X,
                    "y": 330,
                    "width": BODY_W,
                    "height": 48,
                    "text": str(kicker),
                    "fontSize": 30,
                    "fontWeight": "medium",
                    "align": "center",
                    "valign": "middle",
                    "color": "#94A3B8",
                },
            )
        )
        animations.append(_fade("kicker", 0.1, 0.5))

    headline_size = 56 if len(headline) > 48 else 72 if len(headline) > 28 else 88
    elements.append(
        _text(
            "headline",
            {
                "x": BODY_X,
                "y": 390,
                "width": BODY_W,
                "height": 600,
                "text": headline,
                "fontSize": headline_size,
                "fontWeight": "bold",
                "align": "center",
                "valign": "middle",
                "color": "#F9FAFB",
            },
        )
    )
    animations.append(_fade("headline", 0.15, 0.85))

    if sub:
        elements.extend(
            [
                _shape(
                    "rule",
                    {
                        "x": CANVAS_WIDTH / 2 - 100,
                        "y": 1000,
                        "width": 200,
                        "height": 4,
                        "shape": "rect",
                        "fill": "#34D399",
                        "radius": 2,
                    },
                ),
                _text(
                    "sub",
                    {
                        "x": 120,
                        "y": 1030,
                        "width": 840,
                        "height": 280,
                        "text": str(sub),
                        "fontSize": 40,
                        "align": "center",
                        "valign": "top",
                        "color": "#94A3B8",
                    },
                ),
            ]
        )
        animations.extend([_fade("rule", 0.65, 0.95), _fade("sub", 0.85, 1.5)])

    return elements, animations


def _curve_annotation(slots: dict[str, Any], *, scene_title: str) -> tuple[list[dict], list[dict]]:
    chart = dict(slots["chart"])
    annotation = dict(slots["annotation"])
    formula_text = slots.get("formula")
    caption = slots.get("caption")
    elements: list[dict] = [_title(scene_title)]

    box = {"x": 100, "y": 360, "width": 880, "height": 780}
    ranges = {
        "xMin": float(chart["xMin"]),
        "xMax": float(chart["xMax"]),
        "yMin": float(chart["yMin"]),
        "yMax": float(chart["yMax"]),
        "xLabel": chart.get("xLabel"),
        "yLabel": chart.get("yLabel"),
    }
    axes_props = {
        **box,
        **{k: v for k, v in ranges.items() if v is not None},
        "ticks": 8,
        "stroke": "#334155",
        "color": "#94A3B8",
    }
    curve_props = {
        **box,
        **{k: v for k, v in ranges.items() if v is not None},
        "points": chart["points"],
        "smooth": bool(chart.get("smooth", True)),
        "areaFill": bool(chart.get("areaFill", True)),
        "stroke": "#34D399",
        "strokeWidth": 5,
    }
    elements.extend(
        [
            {"id": "axes", "type": "coordinate_system", "props": axes_props},
            {"id": "curve", "type": "function_curve", "props": curve_props},
        ]
    )

    x_span = max(1e-6, ranges["xMax"] - ranges["xMin"])
    y_span = max(1e-6, ranges["yMax"] - ranges["yMin"])
    px = box["x"] + ((float(annotation["at"]["x"]) - ranges["xMin"]) / x_span) * box["width"]
    py = box["y"] + ((ranges["yMax"] - float(annotation["at"]["y"])) / y_span) * box["height"]
    marker_x = clamp(px - 12, box["x"], box["x"] + box["width"] - 24)
    marker_y = clamp(py - 12, box["y"], box["y"] + box["height"] - 24)
    elements.append(
        _shape(
            "marker",
            {
                "x": marker_x,
                "y": marker_y,
                "width": 24,
                "height": 24,
                "shape": "circle",
                "fill": "#F59E0B",
                "stroke": "#FBBF24",
                "strokeWidth": 3,
            },
        )
    )

    ann_w, ann_h = 360, 110
    ax = clamp(px - ann_w / 2, SAFE_LEFT, CANVAS_WIDTH - SAFE_RIGHT - ann_w)
    ay = py - ann_h - 140
    above = ay >= box["y"] + 10
    if not above:
        ay = py + 70
    ay = clamp(ay, box["y"], box["y"] + box["height"] - ann_h)
    elements.append(
        _text(
            "annotation",
            {
                "x": ax,
                "y": ay,
                "width": ann_w,
                "height": ann_h,
                "text": str(annotation["text"]),
                "fontSize": 34,
                "align": "center",
                "valign": "middle",
                "color": "#FCA5A5",
                "fill": "#111827",
                "stroke": "#F87171",
                "strokeWidth": 2,
                "radius": 14,
            },
        )
    )
    elements.append(
        _arrow(
            "annotation_arrow",
            {
                "x": ax + ann_w / 2,
                "y": ay + ann_h if above else ay,
                "x1": ax + ann_w / 2,
                "y1": ay + ann_h if above else ay,
                "x2": marker_x + 12,
                "y2": marker_y + 12,
                "stroke": "#F87171",
                "strokeWidth": 3,
                "head": "end",
            },
        )
    )

    if formula_text:
        elements.append(
            _formula(
                "formula",
                {
                    "x": BODY_X,
                    "y": 1200,
                    "width": BODY_W,
                    "height": 90,
                    "text": str(formula_text),
                    "fontSize": 52,
                    "align": "center",
                    "valign": "middle",
                },
            )
        )
    if caption:
        elements.append(
            _text(
                "caption",
                {
                    "x": BODY_X,
                    "y": 1310,
                    "width": BODY_W,
                    "height": 80,
                    "text": str(caption),
                    "fontSize": 32,
                    "align": "center",
                    "valign": "middle",
                    "color": "#94A3B8",
                },
            )
        )

    animations = [
        _fade("title", 0, 0.4),
        _draw("axes", 0.3, 1.0),
        _draw("curve", 0.8, 2.6),
        _fade("marker", 2.4, 2.8),
        _fade("annotation", 2.8, 3.4),
        _draw("annotation_arrow", 3.2, 3.7),
    ]
    if formula_text:
        animations.append(_fade("formula", 1.4, 2.2))
    if caption:
        animations.append(_fade("caption", 3.4, 4.0))
    return elements, animations


def _bar_comparison(slots: dict[str, Any], *, scene_title: str) -> tuple[list[dict], list[dict]]:
    chart = dict(slots["chart"])
    annotation = dict(slots["annotation"])
    formula_text = slots.get("formula")
    caption = slots.get("caption")
    elements: list[dict] = [_title(scene_title)]

    box = {"x": 100, "y": 360, "width": 880, "height": 780}
    data = [float(value) for value in chart["data"]]
    n = len(data)
    max_abs = max((abs(value) for value in data), default=1.0)
    y_max = max(max_abs, 1.0) * 1.15
    chart_props: dict[str, Any] = {
        **box,
        "data": data,
        "yMax": y_max,
        "fill": "#60A5FA",
        "stroke": "none",
    }
    if chart.get("labels"):
        chart_props["labels"] = chart["labels"]
    elements.append(_bar("chart", chart_props))

    # 与 BarChart 组件的内部布局保持一致，计算被注释柱子的顶部。
    label_font = max(20, min(24, int((box["width"] / n) * 0.22)))
    value_font = max(20, min(24, int((box["width"] / n) * 0.2)))
    bottom_pad = label_font * 1.9 if chart.get("labels") else value_font * 0.6
    baseline = box["y"] + box["height"] - bottom_pad
    plot_h = box["height"] - bottom_pad
    slot = box["width"] / n
    index = int(clamp(float(annotation["index"]), 0, n - 1))
    bar_h = (max(data[index], 0) / y_max) * plot_h
    bar_cx = box["x"] + index * slot + slot / 2
    bar_top = baseline - bar_h
    marker_x = clamp(bar_cx - 12, box["x"], box["x"] + box["width"] - 24)
    marker_y = clamp(bar_top - 12, box["y"], box["y"] + box["height"] - 24)
    elements.append(
        _shape(
            "marker",
            {
                "x": marker_x,
                "y": marker_y,
                "width": 24,
                "height": 24,
                "shape": "circle",
                "fill": "#F59E0B",
                "stroke": "#FBBF24",
                "strokeWidth": 3,
            },
        )
    )

    ann_w, ann_h = 360, 110
    ax = clamp(bar_cx - ann_w / 2, SAFE_LEFT, CANVAS_WIDTH - SAFE_RIGHT - ann_w)
    ay = bar_top - ann_h - 40
    above = ay >= box["y"] + 10
    if not above:
        ay = bar_top + 40
    ay = clamp(ay, box["y"], box["y"] + box["height"] - ann_h)
    elements.append(
        _text(
            "annotation",
            {
                "x": ax,
                "y": ay,
                "width": ann_w,
                "height": ann_h,
                "text": str(annotation["text"]),
                "fontSize": 34,
                "align": "center",
                "valign": "middle",
                "color": "#FCA5A5",
                "fill": "#111827",
                "stroke": "#F87171",
                "strokeWidth": 2,
                "radius": 14,
            },
        )
    )
    elements.append(
        _arrow(
            "annotation_arrow",
            {
                "x": ax + ann_w / 2,
                "y": ay + ann_h if above else ay,
                "x1": ax + ann_w / 2,
                "y1": ay + ann_h if above else ay,
                "x2": marker_x + 12,
                "y2": marker_y + 12,
                "stroke": "#F87171",
                "strokeWidth": 3,
                "head": "end",
            },
        )
    )

    if formula_text:
        elements.append(
            _formula(
                "formula",
                {
                    "x": BODY_X,
                    "y": 1200,
                    "width": BODY_W,
                    "height": 90,
                    "text": str(formula_text),
                    "fontSize": 52,
                    "align": "center",
                    "valign": "middle",
                },
            )
        )
    if caption:
        elements.append(
            _text(
                "caption",
                {
                    "x": BODY_X,
                    "y": 1310,
                    "width": BODY_W,
                    "height": 80,
                    "text": str(caption),
                    "fontSize": 32,
                    "align": "center",
                    "valign": "middle",
                    "color": "#94A3B8",
                },
            )
        )

    animations = [
        _fade("title", 0, 0.4),
        _draw("chart", 0.4, 2.2),
        _fade("marker", 2.0, 2.4),
        _fade("annotation", 2.4, 3.0),
        _draw("annotation_arrow", 2.8, 3.3),
    ]
    if formula_text:
        animations.append(_fade("formula", 1.6, 2.2))
    if caption:
        animations.append(_fade("caption", 3.2, 3.8))
    return elements, animations


def _pipeline(slots: dict[str, Any], *, scene_title: str) -> tuple[list[dict], list[dict]]:
    steps = list(slots["steps"])
    note = slots.get("note")
    elements: list[dict] = [_title(scene_title)]

    box = {"x": 120, "y": 360, "width": 840, "height": 960}
    n = len(steps)
    node_h = 120 if n <= 4 else 110
    gap = 90 if n <= 4 else 50
    total = n * node_h + (n - 1) * gap
    if total > box["height"]:
        node_h = max(78, int((box["height"] - (n - 1) * gap) // n))
        total = n * node_h + (n - 1) * gap
    start_y = max(0, (box["height"] - total) / 2)

    nodes = []
    for i, step in enumerate(steps):
        label = str(step["label"])
        if step.get("detail"):
            label = f"{label}\n{step['detail']}"
        nodes.append(
            {
                "id": f"step_{i + 1}",
                "label": label,
                "x": 80,
                "y": start_y + i * (node_h + gap),
                "width": 680,
                "height": node_h,
            }
        )
    elements.append(
        _flow(
            "flow",
            {
                **box,
                "nodes": nodes,
                "edges": [{"from": f"step_{i + 1}", "to": f"step_{i + 2}"} for i in range(n - 1)],
                "direction": "down",
                "stroke": "#60A5FA",
                "strokeWidth": 3,
                "color": "#94A3B8",
            },
        )
    )
    if note:
        elements.append(
            _text(
                "note",
                {
                    "x": BODY_X,
                    "y": 1360,
                    "width": BODY_W,
                    "height": 80,
                    "text": str(note),
                    "fontSize": 32,
                    "align": "center",
                    "valign": "middle",
                    "color": "#94A3B8",
                },
            )
        )
    animations = [_fade("title", 0, 0.4), _draw("flow", 0.4, 3.2)]
    if note:
        animations.append(_fade("note", 3.0, 3.6))
    return elements, animations


def _token_attention(slots: dict[str, Any], *, scene_title: str) -> tuple[list[dict], list[dict]]:
    tokens = list(slots["tokens"])
    focus = slots.get("focus")
    note = slots.get("note")
    elements: list[dict] = [_title(scene_title)]

    box = {"x": 80, "y": 380, "width": 920, "height": 420}
    n = len(tokens)
    cols = n if n <= 3 else 2 if n <= 4 else 3 if n <= 6 else 4
    rows = math.ceil(n / cols)
    chip_w = 240 if cols <= 3 else 212
    chip_h = 100
    gap_x, gap_y = 24, 28
    grid_w = cols * chip_w + (cols - 1) * gap_x
    grid_h = rows * chip_h + (rows - 1) * gap_y
    start_x = box["x"] + (box["width"] - grid_w) / 2
    start_y = box["y"] + (box["height"] - grid_h) / 2

    def chip_at(index: int) -> dict[str, float]:
        row, col = divmod(index, cols)
        return {
            "x": start_x + col * (chip_w + gap_x),
            "y": start_y + row * (chip_h + gap_y),
            "width": chip_w,
            "height": chip_h,
        }

    focus_index = int(clamp(float(focus) if focus is not None else 0, 0, n - 1))
    focus_chip = chip_at(focus_index)
    focus_cx = focus_chip["x"] + chip_w / 2
    focus_cy = focus_chip["y"] + chip_h / 2

    # 注意力弧线画在 chip 下面。
    for i, token in enumerate(tokens):
        if i == focus_index:
            continue
        chip = chip_at(i)
        weight = float(token.get("weight", 0.35))
        target_cx = chip["x"] + chip["width"] / 2
        target_cy = chip["y"] + chip["height"] / 2
        sx, sy = rect_border_point(focus_cx, focus_cy, chip_w, chip_h, target_cx, target_cy)
        ex, ey = rect_border_point(
            target_cx, target_cy, chip["width"], chip["height"], focus_cx, focus_cy
        )
        elements.append(
            _arrow(
                f"attn_{i + 1}",
                {
                    "x": sx,
                    "y": sy,
                    "x1": sx,
                    "y1": sy,
                    "x2": ex,
                    "y2": ey,
                    "stroke": "#60A5FA",
                    "strokeWidth": 2 + weight * 4,
                    "opacity": 0.3 + weight * 0.5,
                    "head": "end",
                },
            )
        )

    for i, token in enumerate(tokens):
        chip = chip_at(i)
        is_focus = i == focus_index
        elements.append(
            _flow(
                f"token_{i + 1}",
                {
                    **chip,
                    "nodes": [
                        {
                            "id": "chip",
                            "label": str(token["text"]),
                            "x": 0,
                            "y": 0,
                            "width": chip["width"],
                            "height": chip["height"],
                        }
                    ],
                    "edges": [],
                    "direction": "right",
                    "stroke": "#F59E0B" if is_focus else "#60A5FA",
                    "strokeWidth": 4 if is_focus else 2,
                    "fill": "#3A2E12" if is_focus else "#1F2937",
                },
            )
        )

    elements.append(
        _shape(
            "focus",
            {
                "x": focus_chip["x"] - 8,
                "y": focus_chip["y"] - 8,
                "width": chip_w + 16,
                "height": chip_h + 16,
                "shape": "rect",
                "fill": "none",
                "stroke": "#F59E0B",
                "strokeWidth": 4,
                "radius": 16,
            },
        )
    )
    if note:
        elements.append(
            _text(
                "note",
                {
                    "x": BODY_X,
                    "y": 880,
                    "width": BODY_W,
                    "height": 120,
                    "text": str(note),
                    "fontSize": 32,
                    "align": "center",
                    "valign": "middle",
                    "color": "#94A3B8",
                },
            )
        )

    animations = [_fade("title", 0, 0.4)]
    for i in range(n):
        animations.append(_draw(f"token_{i + 1}", 0.4 + i * 0.12, 0.8 + i * 0.12))
    for i in range(n):
        if i != focus_index:
            animations.append(_draw(f"attn_{i + 1}", 1.5 + i * 0.08, 2.1 + i * 0.08))
    animations.append(_fade("focus", 1.4, 1.9))
    if note:
        animations.append(_fade("note", 2.6, 3.2))
    return elements, animations


def materialize_layout(
    layout: dict[str, Any], *, scene_title: str, style: dict[str, Any] | None = None
) -> tuple[list[dict], list[dict]]:
    """把 layout 展开为 (elements, default_animations)。"""
    archetype = layout["archetype"]
    slots = layout.get("slots") or {}
    if archetype == "hero_statement":
        elements, animations = _hero_statement(slots, scene_title=scene_title)
    elif archetype == "curve_annotation":
        elements, animations = _curve_annotation(slots, scene_title=scene_title)
    elif archetype == "bar_comparison":
        elements, animations = _bar_comparison(slots, scene_title=scene_title)
    elif archetype == "pipeline":
        elements, animations = _pipeline(slots, scene_title=scene_title)
    elif archetype == "token_attention":
        elements, animations = _token_attention(slots, scene_title=scene_title)
    else:
        raise ValueError(f"未知布局原型：{archetype}")
    font_scale = float(style.get("fontScale", style.get("font_scale", 1.0))) if style else 1.0
    elements = _apply_density(elements, layout.get("density", "normal"), font_scale)
    elements = _apply_style(elements, style)
    animations = _apply_motion(animations, style.get("motion", "normal") if style else "normal")
    return elements, animations


def _apply_density(elements: list[dict], density: str, font_scale: float = 1.0) -> list[dict]:
    """信息密度：目前作用于文本/公式字号，容器几何保持稳定。"""
    scale = {"compact": 0.9, "normal": 1.0, "comfortable": 1.1}.get(density, 1.0) * font_scale
    if scale == 1.0:
        return elements
    result: list[dict] = []
    for element in elements:
        props = dict(element.get("props") or {})
        if element.get("type") in ("text", "formula") and isinstance(
            props.get("fontSize"), (int, float)
        ):
            props["fontSize"] = round(props["fontSize"] * scale)
            element = {**element, "props": props}
        result.append(element)
    return result


_PALETTES = {
    "emerald": {
        "accent": "#34D399",
        "warm": "#F59E0B",
        "blue": "#60A5FA",
        "warmLight": "#FBBF24",
        "danger": "#F87171",
        "dangerLight": "#FCA5A5",
    },
    "blue": {
        "accent": "#60A5FA",
        "warm": "#FBBF24",
        "blue": "#93C5FD",
        "warmLight": "#FDE68A",
        "danger": "#F87171",
        "dangerLight": "#FCA5A5",
    },
    "violet": {
        "accent": "#A78BFA",
        "warm": "#F472B6",
        "blue": "#C4B5FD",
        "warmLight": "#FBCFE8",
        "danger": "#FB7185",
        "dangerLight": "#FECDD3",
    },
    "amber": {
        "accent": "#FBBF24",
        "warm": "#F97316",
        "blue": "#FCD34D",
        "warmLight": "#FDE68A",
        "danger": "#FB923C",
        "dangerLight": "#FED7AA",
    },
}


def _apply_style(elements: list[dict], style: dict[str, Any] | None) -> list[dict]:
    """把默认配色替换为项目 palette；只替换已知默认色，不碰用户显式指定的其他颜色。"""
    if not style:
        return elements
    palette = _PALETTES.get(str(style.get("palette", "emerald")), _PALETTES["emerald"])
    color_map = {
        "#34D399": palette["accent"],
        "#60A5FA": palette["blue"],
        "#F59E0B": palette["warm"],
        "#FBBF24": palette["warmLight"],
        "#F87171": palette["danger"],
        "#FCA5A5": palette["dangerLight"],
    }
    result: list[dict] = []
    for element in elements:
        props = dict(element.get("props") or {})
        changed = False
        for key in ("color", "stroke", "fill"):
            value = props.get(key)
            if isinstance(value, str) and value.startswith("#"):
                replacement = color_map.get(value.upper())
                if replacement:
                    props[key] = replacement
                    changed = True
        result.append({**element, "props": props} if changed else element)
    return result


def _apply_motion(animations: list[dict], motion: str) -> list[dict]:
    """动效强度：缩放原型默认动画的时间窗口。"""
    scale = {"calm": 1.15, "normal": 1.0, "energetic": 0.85}.get(motion, 1.0)
    if scale == 1.0:
        return animations
    return [
        {
            **animation,
            "start": round(float(animation["start"]) * scale, 2),
            "end": round(float(animation["end"]) * scale, 2),
        }
        for animation in animations
    ]


def clamp_to_safe_area(scene: dict[str, Any]) -> dict[str, Any]:
    """把越界元素推回主体安全区（渲染前的最后一道兜底）。"""
    left, top = SAFE_LEFT, SAFE_TOP
    right, bottom = CANVAS_WIDTH - SAFE_RIGHT, SAFE_BOTTOM
    max_w, max_h = right - left, bottom - top
    elements: list[dict] = []
    for element in scene.get("elements", []):
        props = dict(element.get("props") or {})
        if element.get("type") == "arrow":
            x1, y1 = clamp(float(props["x1"]), left, right), clamp(float(props["y1"]), top, bottom)
            x2, y2 = clamp(float(props["x2"]), left, right), clamp(float(props["y2"]), top, bottom)
            props.update({"x": x1, "y": y1, "x1": x1, "y1": y1, "x2": x2, "y2": y2})
        else:
            width = min(float(props["width"]), max_w)
            height = min(float(props["height"]), max_h)
            props["x"] = clamp(float(props["x"]), left, right - width)
            props["y"] = clamp(float(props["y"]), top, bottom - height)
            props["width"] = width
            props["height"] = height
        elements.append({**element, "props": props})
    return {**scene, "elements": elements}


# ---------------------------------------------------------------------------
# 布局 lint
# ---------------------------------------------------------------------------

_EXEMPT_OVERLAP = {"arrow", "function_curve", "coordinate_system", "flowchart", "bar_chart"}
_CONTAINER_TYPES = {"shape", "bounding_box", "image", "bar_chart", "matrix"}


def _box(element: dict[str, Any]) -> tuple[float, float, float, float]:
    props = element.get("props") or {}
    if element.get("type") == "arrow":
        x1, y1, x2, y2 = (float(props[k]) for k in ("x1", "y1", "x2", "y2"))
        return min(x1, x2), min(y1, y2), abs(x2 - x1), abs(y2 - y1)
    return float(props["x"]), float(props["y"]), float(props["width"]), float(props["height"])


def _intersection(
    a: tuple[float, float, float, float], b: tuple[float, float, float, float]
) -> float:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    w = max(0.0, min(ax + aw, bx + bw) - max(ax, bx))
    h = max(0.0, min(ay + ah, by + bh) - max(ay, by))
    return w * h


def _inside(
    inner: tuple[float, float, float, float], outer: tuple[float, float, float, float]
) -> bool:
    ix, iy, iw, ih = inner
    ox, oy, ow, oh = outer
    return ix >= ox - 2 and iy >= oy - 2 and ix + iw <= ox + ow + 2 and iy + ih <= oy + oh + 2


def _hex_rgb(value: str) -> tuple[float, float, float] | None:
    text = value.strip().lstrip("#")
    if len(text) == 3:
        text = "".join(ch * 2 for ch in text)
    if len(text) != 6:
        return None
    try:
        return tuple(int(text[i : i + 2], 16) / 255 for i in (0, 2, 4))  # type: ignore[return-value]
    except ValueError:
        return None


def _luminance(rgb: tuple[float, float, float]) -> float:
    def channel(value: float) -> float:
        return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(v) for v in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(a: str, b: str) -> float | None:
    rgb_a, rgb_b = _hex_rgb(a), _hex_rgb(b)
    if rgb_a is None or rgb_b is None:
        return None
    la, lb = _luminance(rgb_a), _luminance(rgb_b)
    light, dark = max(la, lb), min(la, lb)
    return (light + 0.05) / (dark + 0.05)


def lint_layout(scene: dict[str, Any]) -> list[SceneIssue]:
    """检查物化后的布局：安全区、重叠、文本溢出、字号、对比度。"""
    issues: list[SceneIssue] = []
    elements = scene.get("elements") or []
    background = (scene.get("canvas") or {}).get("background", "#0E1116")
    left, top = SAFE_LEFT, SAFE_TOP
    right, bottom = CANVAS_WIDTH - SAFE_RIGHT, SAFE_BOTTOM

    for index, element in enumerate(elements):
        props = element.get("props") or {}
        x, y, w, h = _box(element)
        if x < left - 1 or y < top - 1 or x + w > right + 1 or y + h > bottom + 1:
            issues.append(
                SceneIssue(
                    f"elements[{index}].props",
                    f'元素 "{element.get("id")}" 越出安全区'
                    f"（x {x:.0f}~{x + w:.0f}，y {y:.0f}~{y + h:.0f}；"
                    f"安全区为 x {left}~{right}、y {top}~{bottom}）",
                )
            )

        element_type = element.get("type")
        if element_type not in ("text", "formula"):
            continue
        font_size = float(props.get("fontSize") or (40 if element_type == "text" else 56))
        if font_size < 20:
            issues.append(
                SceneIssue(
                    f"elements[{index}].props.fontSize",
                    f'元素 "{element.get("id")}" 字号 {font_size:.0f}px 低于最小可读字号 20px',
                )
            )
        text = str(props.get("text") or "")
        widest = max((measure_em(line) * font_size for line in text.split("\n")), default=0)
        if element_type == "formula" and widest > float(props["width"]) * 1.1:
            issues.append(
                SceneIssue(
                    f"elements[{index}].props.text",
                    f'公式 "{element.get("id")}" 实测宽度约 {widest:.0f}px，'
                    f"超过容器 {float(props['width']):.0f}px",
                )
            )
        if element_type == "text":
            lines = max(
                1, math.ceil(measure_em(text) * font_size / max(1.0, float(props["width"])))
            )
            required = lines * font_size * 1.3
            if required > float(props["height"]) * 1.3:
                issues.append(
                    SceneIssue(
                        f"elements[{index}].props.height",
                        f'文本 "{element.get("id")}" 预计需要 {required:.0f}px 高度，'
                        f"超过容器 {float(props['height']):.0f}px",
                    )
                )
        color = str(props.get("color") or ("#F9FAFB" if element_type == "text" else "#E5E7EB"))
        bg = str(props.get("fill")) if element_type == "text" and props.get("fill") else background
        ratio = _contrast(color, bg)
        if ratio is not None and ratio < 3.0:
            issues.append(
                SceneIssue(
                    f"elements[{index}].props.color",
                    f'元素 "{element.get("id")}" 文字与背景对比度 {ratio:.1f}:1 偏低',
                )
            )

    for i in range(len(elements)):
        for j in range(i + 1, len(elements)):
            a, b = elements[i], elements[j]
            if a.get("type") in _EXEMPT_OVERLAP or b.get("type") in _EXEMPT_OVERLAP:
                continue
            box_a, box_b = _box(a), _box(b)
            overlap = _intersection(box_a, box_b)
            if overlap <= 0:
                continue
            min_area = min(box_a[2] * box_a[3], box_b[2] * box_b[3])
            if overlap < min_area * 0.18:
                continue
            a_text = a.get("type") in ("text", "formula")
            b_text = b.get("type") in ("text", "formula")
            if a_text and b.get("type") in _CONTAINER_TYPES and _inside(box_a, box_b):
                continue
            if b_text and a.get("type") in _CONTAINER_TYPES and _inside(box_b, box_a):
                continue
            issues.append(
                SceneIssue(
                    f"elements[{j}].props",
                    f'元素 "{b.get("id")}" 与 "{a.get("id")}" '
                    f"重叠约 {overlap / min_area * 100:.0f}%，请调整位置或尺寸",
                )
            )

    return issues
