"""布局原型：把 LLM 的内容槽位展开为带确定几何的元素。

与 packages/animation/src/layouts.ts 保持等价：服务端在 LLM 输出进入系统时物化
（并做布局 lint），客户端在渲染 layout-only 场景时展开。两侧的几何与标题取值必须一致。

颜色与字号一律写成设计令牌名（app.core.tokens）：配色在渲染时跟随场景的样式预设，
不在物化时把色值烙进元素。视觉值（间距、圆角、描边、动画时长）全部取自令牌。
"""

from __future__ import annotations

import math
import re
from typing import Any

from app.core.formula import latex_plain_text, resolve_formula_format
from app.core.tokens import resolve_color, resolve_font_size, resolve_tokens
from app.schemas.issues import SceneIssue

_CJK = re.compile(r"[\u2e80-\u9fff\uf900-\ufaff\uff00-\uffef\u3000-\u303f]")
_WIDE = re.compile(r"[\u2190-\u21ff\u2200-\u22ff\u27f0-\u27ff]")

# 关键点标记的边长：曲线与柱状图注释共用。
_MARKER = 24


def clamp(value: float, low: float, high: float) -> float:
    return min(high, max(low, value))


def _round2(value: float) -> float:
    """与 JS 的 Math.round(value * 100) / 100 一致。"""
    return math.floor(value * 100 + 0.5) / 100


def _round(value: float) -> int:
    """与 JS 的 Math.round 一致（.5 远离零），保证两侧物化的字号相同。"""
    return math.floor(value + 0.5)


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


def _fade(tokens: dict[str, Any], target: str, start: float, duration: str) -> dict[str, Any]:
    """默认动画的时长一律取自动效令牌；开始时间是编排时间轴，按内容节奏手写。"""
    return {
        "type": "fade_in",
        "target": target,
        "start": start,
        "end": _round2(start + tokens["duration"][duration]),
        "easing": tokens["easing"]["enter"],
    }


def _draw(tokens: dict[str, Any], target: str, start: float, duration: str) -> dict[str, Any]:
    return {
        "type": "draw",
        "target": target,
        "start": start,
        "end": _round2(start + tokens["duration"][duration]),
        "easing": tokens["easing"]["standard"],
    }


# 标题在标题区放不下时依次退让的字阶：从「镜头标题」逐级变小，最小到正文字号。
_TITLE_FALLBACKS = ("title", "subtitle", "callout", "body")
# 单行标题的盒子高度（标题区里上下留白之后的高度）。
_TITLE_MIN_HEIGHT = 90


def fit_title(text_value: str, tokens: dict[str, Any]) -> tuple[str, str, int]:
    """让标题放得进标题区，返回 (文字, 字阶令牌名, 盒子高度)。

    标题区只有 130px 高：「title」字号一行放得下约 16 个字，更长的标题折成两行就超出了，
    布局检查会判「文本高度超过容器」，稍长一点的标题就要白白重试。放不下时逐级换小一档的
    字阶（仍是可读的字号以上），盒子随行数长高；极长的标题退到最小一档后按容量截断。
    与前端 fitTitle 等价：行数按略窄的宽度估，两侧的文本度量有出入，留 5% 余量免得差一行。
    """
    zone = tokens["zones"]["title"]
    zone_height = float(zone["height"])
    line_height = tokens["lineHeight"]["normal"]
    usable = float(zone["width"]) * 0.95

    def lines_of(value: str, size: float) -> int:
        return max(1, math.ceil(measure_em(value) * size / usable))

    def box_height(needed: float) -> int:
        return min(int(zone_height), max(_TITLE_MIN_HEIGHT, math.ceil(needed) + 8))

    for name in _TITLE_FALLBACKS:
        size = float(tokens["type"][name])
        needed = lines_of(text_value, size) * size * line_height
        if needed <= zone_height:
            return text_value, name, box_height(needed)

    # 最小一档也放不下：按这一档在标题区里的容量截断，留一个字给省略号。
    size = float(tokens["type"][_TITLE_FALLBACKS[-1]])
    max_lines = max(1, math.floor(zone_height / (size * line_height)))
    budget = usable * max_lines - size
    kept, used = "", 0.0
    for char in text_value:
        width = measure_em(char) * size
        if used + width > budget:
            break
        kept += char
        used += width
    return kept.rstrip() + "…", _TITLE_FALLBACKS[-1], box_height(max_lines * size * line_height)


def title_element(text_value: str, tokens: dict[str, Any]) -> dict[str, Any]:
    """镜头标题。hero_statement 没有标题槽位，用场景标题；其余原型的标题来自 slots.title。"""
    zone = tokens["zones"]["title"]
    text_value, font_size, height = fit_title(text_value, tokens)
    return _text(
        "title",
        {
            "x": zone["x"],
            # 在标题区内垂直居中：单行时仍是 y=220、高 90。
            "y": _round2(zone["y"] + (zone["height"] - height) / 2),
            "width": zone["width"],
            "height": height,
            "text": text_value,
            "fontSize": font_size,
            "fontWeight": tokens["weight"]["strong"],
            "align": "center",
            "valign": "middle",
            "color": "text",
        },
    )


def _hero_statement(
    slots: dict[str, Any], *, scene_title: str, tokens: dict[str, Any]
) -> tuple[list[dict], list[dict]]:
    kicker = slots.get("kicker")
    headline = str(slots["headline"])
    sub = slots.get("sub")
    body_x, body_w = tokens["zones"]["body"]["x"], tokens["zones"]["body"]["width"]
    hero = tokens["layouts"]["hero"]
    elements: list[dict] = [title_element(scene_title, tokens)]
    animations: list[dict] = [_fade(tokens, "title", 0, "short")]

    if kicker:
        elements.append(
            _text(
                "kicker",
                {
                    "x": body_x,
                    "y": hero["kicker"]["y"],
                    "width": body_w,
                    "height": hero["kicker"]["height"],
                    "text": str(kicker),
                    "fontSize": "label",
                    "fontWeight": tokens["weight"]["medium"],
                    "align": "center",
                    "valign": "middle",
                    "color": "muted",
                },
            )
        )
        animations.append(_fade(tokens, "kicker", 0.1, "short"))

    headline_size = (
        "title" if len(headline) > 48 else "headline" if len(headline) > 28 else "display"
    )
    elements.append(
        _text(
            "headline",
            {
                "x": body_x,
                "y": hero["headline"]["y"],
                "width": body_w,
                "height": hero["headline"]["height"],
                "text": headline,
                "fontSize": headline_size,
                "fontWeight": tokens["weight"]["strong"],
                "align": "center",
                "valign": "middle",
                "color": "text",
            },
        )
    )
    animations.append(_fade(tokens, "headline", 0.15, "medium"))

    if sub:
        elements.extend(
            [
                _shape(
                    "rule",
                    {
                        "x": tokens["canvas"]["width"] / 2 - hero["rule"]["width"] / 2,
                        "y": hero["rule"]["y"],
                        "width": hero["rule"]["width"],
                        "height": hero["rule"]["height"],
                        "shape": "rect",
                        "fill": "accent",
                        "radius": tokens["radius"]["rule"],
                    },
                ),
                _text(
                    "sub",
                    {
                        "x": hero["sub"]["x"],
                        "y": hero["sub"]["y"],
                        "width": hero["sub"]["width"],
                        "height": hero["sub"]["height"],
                        "text": str(sub),
                        "fontSize": "subtitle",
                        "align": "center",
                        "valign": "top",
                        "color": "muted",
                    },
                ),
            ]
        )
        animations.extend(
            [_fade(tokens, "rule", 0.65, "micro"), _fade(tokens, "sub", 0.85, "medium")]
        )

    return elements, animations


def _curve_annotation(
    slots: dict[str, Any], tokens: dict[str, Any]
) -> tuple[list[dict], list[dict]]:
    chart = dict(slots["chart"])
    annotation = dict(slots["annotation"])
    formula_text = slots.get("formula")
    caption = slots.get("caption")
    elements: list[dict] = [title_element(str(slots["title"]), tokens)]

    box = dict(tokens["layouts"]["chart"])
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
        "stroke": "border",
        "color": "muted",
    }
    curve_props = {
        **box,
        **{k: v for k, v in ranges.items() if v is not None},
        "points": chart["points"],
        "smooth": bool(chart.get("smooth", True)),
        "areaFill": bool(chart.get("areaFill", True)),
        "stroke": "accent",
        "strokeWidth": tokens["stroke"]["heavy"],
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
    marker_x = clamp(px - _MARKER / 2, box["x"], box["x"] + box["width"] - _MARKER)
    marker_y = clamp(py - _MARKER / 2, box["y"], box["y"] + box["height"] - _MARKER)
    elements.append(_marker(marker_x, marker_y, tokens))

    # 注释卡片优先放在数据点上方；空间不足时放到下方。
    annotation_box = tokens["layouts"]["annotation"]
    ann_w, ann_h = annotation_box["width"], annotation_box["height"]
    ax = clamp(
        px - ann_w / 2,
        tokens["safeArea"]["left"],
        tokens["canvas"]["width"] - tokens["safeArea"]["right"] - ann_w,
    )
    ay = py - ann_h - tokens["space"]["calloutLead"]
    above = ay >= box["y"] + tokens["space"]["calloutClear"]
    if not above:
        ay = py + tokens["space"]["calloutDrop"]
    ay = clamp(ay, box["y"], box["y"] + box["height"] - ann_h)
    elements.extend(
        [
            _annotation_card(ax, ay, ann_w, ann_h, str(annotation["text"]), tokens),
            _annotation_arrow(ax, ay, ann_w, ann_h, above, marker_x, marker_y, tokens),
        ]
    )

    if formula_text:
        elements.append(_body_formula(str(formula_text), tokens["layouts"]["formula"]))
    if caption:
        elements.append(_caption(str(caption), tokens["layouts"]["caption"]))

    animations = [
        _fade(tokens, "title", 0, "short"),
        _draw(tokens, "axes", 0.3, "medium"),
        _draw(tokens, "curve", 0.8, "long"),
        _fade(tokens, "marker", 2.4, "short"),
        _fade(tokens, "annotation", 2.8, "medium"),
        _draw(tokens, "annotation_arrow", 3.2, "short"),
    ]
    if formula_text:
        animations.append(_fade(tokens, "formula", 1.4, "medium"))
    if caption:
        animations.append(_fade(tokens, "caption", 3.4, "medium"))
    return elements, animations


def _marker(x: float, y: float, tokens: dict[str, Any]) -> dict[str, Any]:
    return _shape(
        "marker",
        {
            "x": x,
            "y": y,
            "width": _MARKER,
            "height": _MARKER,
            "shape": "circle",
            "fill": "warm",
            "stroke": "warmLight",
            "strokeWidth": tokens["stroke"]["medium"],
        },
    )


def _annotation_card(
    x: float, y: float, w: float, h: float, text: str, tokens: dict[str, Any]
) -> dict[str, Any]:
    return _text(
        "annotation",
        {
            "x": x,
            "y": y,
            "width": w,
            "height": h,
            "text": text,
            "fontSize": "callout",
            "align": "center",
            "valign": "middle",
            "color": "dangerLight",
            "fill": "inset",
            "stroke": "danger",
            "strokeWidth": tokens["stroke"]["thin"],
            "radius": tokens["radius"]["card"],
        },
    )


def _annotation_arrow(
    x: float,
    y: float,
    w: float,
    h: float,
    above: bool,
    marker_x: float,
    marker_y: float,
    tokens: dict[str, Any],
) -> dict[str, Any]:
    start_y = y + h if above else y
    return _arrow(
        "annotation_arrow",
        {
            "x": x + w / 2,
            "y": start_y,
            "x1": x + w / 2,
            "y1": start_y,
            "x2": marker_x + _MARKER / 2,
            "y2": marker_y + _MARKER / 2,
            "stroke": "danger",
            "strokeWidth": tokens["stroke"]["medium"],
            "head": "end",
        },
    )


def _body_formula(text: str, box: dict[str, Any]) -> dict[str, Any]:
    return _formula(
        "formula",
        {
            "x": box["x"],
            "y": box["y"],
            "width": box["width"],
            "height": box["height"],
            "text": text,
            "fontSize": "formula",
            "align": "center",
            "valign": "middle",
        },
    )


def _caption(text: str, box: dict[str, Any]) -> dict[str, Any]:
    return _text(
        "caption",
        {
            "x": box["x"],
            "y": box["y"],
            "width": box["width"],
            "height": box["height"],
            "text": text,
            "fontSize": "body",
            "align": "center",
            "valign": "middle",
            "color": "muted",
        },
    )


def _bar_comparison(slots: dict[str, Any], tokens: dict[str, Any]) -> tuple[list[dict], list[dict]]:
    chart = dict(slots["chart"])
    annotation = dict(slots["annotation"])
    formula_text = slots.get("formula")
    caption = slots.get("caption")
    elements: list[dict] = [title_element(str(slots["title"]), tokens)]

    box = dict(tokens["layouts"]["chart"])
    data = [float(value) for value in chart["data"]]
    n = len(data)
    max_abs = max((abs(value) for value in data), default=1.0)
    y_max = max(max_abs, 1.0) * 1.15
    chart_props: dict[str, Any] = {
        **box,
        "data": data,
        "yMax": y_max,
        "fill": "blue",
        "stroke": "none",
    }
    if chart.get("labels"):
        chart_props["labels"] = chart["labels"]
    elements.append(_bar("chart", chart_props))

    # 与 BarChart 组件的内部布局保持一致，计算被注释柱子的顶部。
    label_font = max(
        tokens["type"]["tick"], min(tokens["type"]["caption"], int((box["width"] / n) * 0.22))
    )
    value_font = max(
        tokens["type"]["tick"], min(tokens["type"]["caption"], int((box["width"] / n) * 0.2))
    )
    bottom_pad = label_font * 1.9 if chart.get("labels") else value_font * 0.6
    baseline = box["y"] + box["height"] - bottom_pad
    plot_h = box["height"] - bottom_pad
    slot = box["width"] / n
    index = int(clamp(float(annotation["index"]), 0, n - 1))
    bar_h = (max(data[index], 0) / y_max) * plot_h
    bar_cx = box["x"] + index * slot + slot / 2
    bar_top = baseline - bar_h
    marker_x = clamp(bar_cx - _MARKER / 2, box["x"], box["x"] + box["width"] - _MARKER)
    marker_y = clamp(bar_top - _MARKER / 2, box["y"], box["y"] + box["height"] - _MARKER)
    elements.append(_marker(marker_x, marker_y, tokens))

    annotation_box = tokens["layouts"]["annotation"]
    ann_w, ann_h = annotation_box["width"], annotation_box["height"]
    ax = clamp(
        bar_cx - ann_w / 2,
        tokens["safeArea"]["left"],
        tokens["canvas"]["width"] - tokens["safeArea"]["right"] - ann_w,
    )
    ay = bar_top - ann_h - tokens["space"]["calloutGap"]
    above = ay >= box["y"] + tokens["space"]["calloutClear"]
    if not above:
        ay = bar_top + tokens["space"]["calloutGap"]
    ay = clamp(ay, box["y"], box["y"] + box["height"] - ann_h)
    elements.extend(
        [
            _annotation_card(ax, ay, ann_w, ann_h, str(annotation["text"]), tokens),
            _annotation_arrow(ax, ay, ann_w, ann_h, above, marker_x, marker_y, tokens),
        ]
    )

    if formula_text:
        elements.append(_body_formula(str(formula_text), tokens["layouts"]["formula"]))
    if caption:
        elements.append(_caption(str(caption), tokens["layouts"]["caption"]))

    animations = [
        _fade(tokens, "title", 0, "short"),
        _draw(tokens, "chart", 0.4, "long"),
        _fade(tokens, "marker", 2.0, "short"),
        _fade(tokens, "annotation", 2.4, "medium"),
        _draw(tokens, "annotation_arrow", 2.8, "short"),
    ]
    if formula_text:
        animations.append(_fade(tokens, "formula", 1.6, "medium"))
    if caption:
        animations.append(_fade(tokens, "caption", 3.2, "medium"))
    return elements, animations


def _pipeline(slots: dict[str, Any], tokens: dict[str, Any]) -> tuple[list[dict], list[dict]]:
    steps = list(slots["steps"])
    note = slots.get("note")
    body_x, body_w = tokens["zones"]["body"]["x"], tokens["zones"]["body"]["width"]
    elements: list[dict] = [title_element(str(slots["title"]), tokens)]

    spec = tokens["layouts"]["pipeline"]
    box = dict(spec["box"])
    # 竖屏的节点规格给出 x 与宽度，横屏的给出最大宽度与高度。
    node_spec = spec["node"]
    n = len(steps)
    gap = tokens["space"]["nodeGap"] if n <= 4 else tokens["space"]["nodeGapDense"]
    nodes = []

    def node(i: int, *, x: float, y: float, width: float, height: float) -> dict[str, Any]:
        step = steps[i]
        label = str(step["label"])
        if step.get("detail"):
            label = f"{label}\n{step['detail']}"
        return {
            "id": f"step_{i + 1}",
            "label": label,
            "x": x,
            "y": y,
            "width": width,
            "height": height,
        }

    if spec["direction"] == "right":
        # 横屏：从左到右排开，宽度按剩余空间均分。
        node_w = min(node_spec["width"], math.floor((box["width"] - (n - 1) * gap) / n))
        node_h = node_spec["height"]
        start_x = max(0, (box["width"] - (n * node_w + (n - 1) * gap)) / 2)
        start_y = max(0, (box["height"] - node_h) / 2)
        for i in range(n):
            nodes.append(
                node(i, x=start_x + i * (node_w + gap), y=start_y, width=node_w, height=node_h)
            )
    else:
        # 竖屏：自上而下叠放，放不下就压低高度。
        node_h = 120 if n <= 4 else 110
        total = n * node_h + (n - 1) * gap
        if total > box["height"]:
            node_h = max(78, math.floor((box["height"] - (n - 1) * gap) / n))
            total = n * node_h + (n - 1) * gap
        start_y = max(0, (box["height"] - total) / 2)
        for i in range(n):
            nodes.append(
                node(
                    i,
                    x=node_spec["x"],
                    y=start_y + i * (node_h + gap),
                    width=node_spec["width"],
                    height=node_h,
                )
            )
    elements.append(
        _flow(
            "flow",
            {
                **box,
                "nodes": nodes,
                "edges": [{"from": f"step_{i + 1}", "to": f"step_{i + 2}"} for i in range(n - 1)],
                "direction": spec["direction"],
                "stroke": "blue",
                "strokeWidth": tokens["stroke"]["medium"],
                "color": "muted",
            },
        )
    )
    if note:
        elements.append(
            _text(
                "note",
                {
                    "x": body_x,
                    "y": spec["note"]["y"],
                    "width": body_w,
                    "height": spec["note"]["height"],
                    "text": str(note),
                    "fontSize": "body",
                    "align": "center",
                    "valign": "middle",
                    "color": "muted",
                },
            )
        )
    animations = [_fade(tokens, "title", 0, "short"), _draw(tokens, "flow", 0.4, "extended")]
    if note:
        animations.append(_fade(tokens, "note", 3.0, "medium"))
    return elements, animations


def _token_attention(
    slots: dict[str, Any], tokens: dict[str, Any]
) -> tuple[list[dict], list[dict]]:
    items = list(slots["tokens"])
    focus = slots.get("focus")
    note = slots.get("note")
    body_x, body_w = tokens["zones"]["body"]["x"], tokens["zones"]["body"]["width"]
    elements: list[dict] = [title_element(str(slots["title"]), tokens)]

    spec = tokens["layouts"]["tokens"]
    box = dict(spec["box"])
    n = len(items)
    # 每行放几列随画幅走（竖屏最多 4 列，横屏一行排开）。
    columns = spec["columns"]
    cols = columns[min(n, len(columns)) - 1]
    rows = math.ceil(n / cols)
    gap_x, gap_y = tokens["space"]["md"], tokens["space"]["chipGapY"]
    pad = tokens["space"]["focusPad"]
    # chip 超出轨道宽度时按剩余空间收窄；焦点描边比 chip 外扩 focusPad，
    # 整排（含描边）也要落在安全区内。
    box_center = box["x"] + box["width"] / 2
    room = min(
        box["width"],
        2
        * min(
            box_center - pad - tokens["safeArea"]["left"],
            tokens["canvas"]["width"] - tokens["safeArea"]["right"] - pad - box_center,
        ),
    )
    chip_w = min(
        spec["chipWidth"] if cols <= 3 else spec["denseChipWidth"],
        math.floor((room - (cols - 1) * gap_x) / cols),
    )
    chip_h = spec["chipHeight"]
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
    for i, token in enumerate(items):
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
                    "stroke": "blue",
                    "strokeWidth": tokens["stroke"]["thin"] + weight * tokens["stroke"]["thick"],
                    "opacity": 0.3 + weight * 0.5,
                    "head": "end",
                },
            )
        )

    for i, token in enumerate(items):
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
                    "stroke": "warm" if is_focus else "blue",
                    "strokeWidth": tokens["stroke"]["thick"]
                    if is_focus
                    else tokens["stroke"]["thin"],
                    "fill": "warmTint" if is_focus else "panel",
                },
            )
        )

    elements.append(
        _shape(
            "focus",
            {
                "x": focus_chip["x"] - pad,
                "y": focus_chip["y"] - pad,
                "width": chip_w + pad * 2,
                "height": chip_h + pad * 2,
                "shape": "rect",
                "fill": "none",
                "stroke": "warm",
                "strokeWidth": tokens["stroke"]["thick"],
                "radius": tokens["radius"]["focus"],
            },
        )
    )
    if note:
        elements.append(
            _text(
                "note",
                {
                    "x": body_x,
                    "y": spec["note"]["y"],
                    "width": body_w,
                    "height": spec["note"]["height"],
                    "text": str(note),
                    "fontSize": "body",
                    "align": "center",
                    "valign": "middle",
                    "color": "muted",
                },
            )
        )

    stagger = tokens["stagger"]
    animations = [_fade(tokens, "title", 0, "short")]
    for i in range(n):
        animations.append(_draw(tokens, f"token_{i + 1}", _round2(0.4 + i * stagger), "short"))
    for i in range(n):
        if i != focus_index:
            animations.append(_draw(tokens, f"attn_{i + 1}", _round2(1.5 + i * stagger), "medium"))
    animations.append(_fade(tokens, "focus", 1.4, "short"))
    if note:
        animations.append(_fade(tokens, "note", 2.6, "medium"))
    return elements, animations


def materialize_layout(
    layout: dict[str, Any],
    *,
    scene_title: str,
    style: dict[str, Any] | None = None,
    canvas: dict[str, Any] | None = None,
) -> tuple[list[dict], list[dict]]:
    """把 layout 展开为 (elements, default_animations)。

    scene_title 只用于 hero_statement（没有标题槽位）；其余原型的标题取 slots.title。
    几何随画幅走：给出场景画布时按它取安全区、分区与原型几何（竖屏 / 横屏）。
    """
    tokens = resolve_tokens(style, canvas)
    archetype = layout["archetype"]
    slots = layout.get("slots") or {}
    if archetype == "hero_statement":
        elements, animations = _hero_statement(slots, scene_title=scene_title, tokens=tokens)
    elif archetype == "curve_annotation":
        elements, animations = _curve_annotation(slots, tokens)
    elif archetype == "bar_comparison":
        elements, animations = _bar_comparison(slots, tokens)
    elif archetype == "pipeline":
        elements, animations = _pipeline(slots, tokens)
    elif archetype == "token_attention":
        elements, animations = _token_attention(slots, tokens)
    else:
        raise ValueError(f"未知布局原型：{archetype}")
    elements = _apply_density(elements, layout.get("density", "normal"), tokens)
    animations = _apply_motion(
        animations, tokens, style.get("motion", "normal") if style else "normal"
    )
    return elements, animations


def _apply_density(elements: list[dict], density: str, tokens: dict[str, Any]) -> list[dict]:
    """信息密度目前作用于文本 / 公式字号，容器几何保持稳定。

    默认密度与字号缩放下保留字阶令牌名（渲染时解析，跟随项目预设）；否则物化为具体像素。
    """
    scale = tokens["density"].get(density, 1.0) * tokens["fontScale"]
    if scale == 1.0:
        return elements
    result: list[dict] = []
    for element in elements:
        props = dict(element.get("props") or {})
        size = props.get("fontSize")
        if element.get("type") in ("text", "formula") and size is not None:
            base = tokens["typeBase"][size] if isinstance(size, str) else size
            props["fontSize"] = _round(base * scale)
            element = {**element, "props": props}
        result.append(element)
    return result


def _apply_motion(animations: list[dict], tokens: dict[str, Any], motion: str) -> list[dict]:
    """动效强度：缩放原型默认动画的时间窗口。"""
    scale = tokens["motion"].get(motion, 1.0)
    if scale == 1.0:
        return animations
    return [
        {
            **animation,
            "start": _round2(float(animation["start"]) * scale),
            "end": _round2(float(animation["end"]) * scale),
        }
        for animation in animations
    ]


def clamp_to_safe_area(scene: dict[str, Any]) -> dict[str, Any]:
    """把越界元素推回主体安全区（渲染前的最后一道兜底）。安全区按场景自己的画幅取。"""
    tokens = resolve_tokens(None, scene.get("canvas"))
    left, top = tokens["safeArea"]["left"], tokens["safeArea"]["top"]
    right = tokens["canvas"]["width"] - tokens["safeArea"]["right"]
    bottom = tokens["safeArea"]["bottom"]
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

_EXEMPT_OVERLAP = {
    "arrow",
    "function_curve",
    "coordinate_system",
    "flowchart",
    "bar_chart",
    "line_chart",
}
_TEXT_TYPES = {"text", "formula"}
_CONTAINER_TYPES = {
    "shape",
    "bounding_box",
    "image",
    "video",
    "bar_chart",
    "line_chart",
    "matrix",
    "feature_map",
    "code",
    "iou_demo",
}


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
    """检查物化后的布局：安全区、重叠、文本溢出、字号、对比度。

    颜色与字号令牌先按场景的样式预设解析成具体值再判断。
    """
    issues: list[SceneIssue] = []
    elements = scene.get("elements") or []
    tokens = resolve_tokens(scene.get("style"), scene.get("canvas"))
    background = resolve_color((scene.get("canvas") or {}).get("background", "background"), tokens)
    left, top = tokens["safeArea"]["left"], tokens["safeArea"]["top"]
    right = tokens["canvas"]["width"] - tokens["safeArea"]["right"]
    bottom = tokens["safeArea"]["bottom"]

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
        # 最小可读字号取未缩放的基础字阶：项目的字号缩放不能把下限一起压低。
        min_size = tokens["typeBase"]["tick"]
        font_size = resolve_font_size(props.get("fontSize"), tokens) or (
            tokens["type"]["subtitle"] if element_type == "text" else tokens["type"]["title"]
        )
        if font_size < min_size:
            issues.append(
                SceneIssue(
                    f"elements[{index}].props.fontSize",
                    f'元素 "{element.get("id")}" 字号 {font_size:.0f}px '
                    f"低于最小可读字号 {min_size}px",
                )
            )
        text = str(props.get("text") or "")
        # LaTeX 公式的宽度只能按去掉排版记号后的可见文本估算；渲染端会按真实排版宽度自动缩放。
        lint_text = (
            latex_plain_text(text)
            if element_type == "formula" and resolve_formula_format(props) == "latex"
            else text
        )
        widest = max((measure_em(line) * font_size for line in lint_text.split("\n")), default=0)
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
            required = lines * font_size * tokens["lineHeight"]["normal"]
            if required > float(props["height"]) * 1.3:
                issues.append(
                    SceneIssue(
                        f"elements[{index}].props.height",
                        f'文本 "{element.get("id")}" 预计需要 {required:.0f}px 高度，'
                        f"超过容器 {float(props['height']):.0f}px",
                    )
                )
        color = resolve_color(
            props.get("color") or ("text" if element_type == "text" else "soft"), tokens
        )
        bg = (
            resolve_color(props.get("fill"), tokens)
            if element_type == "text" and props.get("fill")
            else background
        )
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
            a_text = a.get("type") in _TEXT_TYPES
            b_text = b.get("type") in _TEXT_TYPES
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
