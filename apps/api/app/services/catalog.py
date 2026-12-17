"""提供给 LLM 的组件与动画目录（与 packages/scene-dsl 的 Schema 同步维护）。"""

from __future__ import annotations

ELEMENT_CATALOG: dict[str, dict] = {
    "text": {
        "desc": "文本 / 标题。",
        "props": "text(必填)、fontSize(默认48)、fontWeight(normal|medium|bold)、color、align(left|center|right)",
    },
    "formula": {
        "desc": "数学公式，使用 Unicode 数学符号纯文本（如 θ ← θ − η·∇J(θ)），不要使用 LaTeX。",
        "props": "text(必填)、fontSize(默认56)、color",
    },
    "bounding_box": {
        "desc": "检测框 / 矩形区域。",
        "props": "stroke、fill、strokeWidth、label",
    },
    "shape": {
        "desc": "矩形、圆、椭圆。",
        "props": "shape(rect|circle|ellipse)、stroke、fill、strokeWidth、radius",
    },
    "arrow": {
        "desc": "箭头 / 连线，端点为画布绝对坐标。",
        "props": "x1,y1,x2,y2(必填，x,y 设为 x1,y1)、stroke、strokeWidth、head(end|none|both)、label",
    },
    "coordinate_system": {
        "desc": "坐标系：网格 + 轴 + 刻度。",
        "props": "xMin,xMax,yMin,yMax(必填)、xLabel、yLabel、ticks(0~20 的整数，默认 8)",
    },
    "function_curve": {
        "desc": "函数曲线 / 折线，points 使用数据坐标，与坐标系使用相同范围。",
        "props": "xMin,xMax,yMin,yMax(必填)、points:[{x,y}](≥2个)、smooth、areaFill、stroke、strokeWidth",
    },
    "flowchart": {
        "desc": "流程图，节点坐标相对元素盒的左上角。",
        "props": "nodes:[{id,label,x,y,width,height}]、edges:[{from,to,label?}]、direction",
    },
    "bar_chart": {
        "desc": "柱状图。",
        "props": "data:[number]、labels:[string]、yMax、fill",
    },
    "matrix": {
        "desc": "矩阵 / Tensor。",
        "props": "values:[[number]]、label",
    },
    "image": {
        "desc": "图片（绝对 URL）。",
        "props": "src(必填)、fit(contain|cover)、label",
    },
}

ANIMATION_CATALOG: dict[str, str] = {
    "move": "位移：{type:'move', target, start, end, to:{x,y}}。首尾相接的多个 move 会链式衔接。",
    "scale": "缩放：{type:'scale', target, start, end, to:{scale}}，以元素中心为原点。",
    "fade_in": "淡入：{type:'fade_in', target, start, end}。start 之前元素不可见。",
    "fade_out": "淡出：{type:'fade_out', target, start, end}。",
    "highlight": "高亮：{type:'highlight', target, start, end}，在窗口内脉冲式加粗变亮。",
    "draw": "线条绘制：{type:'draw', target, start, end}，适用于曲线、箭头、坐标轴、流程图、柱状图。",
    "text_change": "文本分段变化：{type:'text_change', target, start, end, steps:[{time,text}]}，只能作用于 text/formula。",
}

BOX_PROPS = (
    "所有盒状元素（text/formula/bounding_box/shape/coordinate_system/function_curve/flowchart/"
    "bar_chart/matrix/image）都有 x, y, width, height（画布像素，左上角），"
    "可选 stroke、fill、strokeWidth、opacity(0~1)、label、color。"
)


def dsl_reference() -> str:
    lines = ["## 可用元素类型（type）"]
    for name, meta in ELEMENT_CATALOG.items():
        lines.append(f"- {name}：{meta['desc']} props：{meta['props']}")
    lines.append("")
    lines.append("## 通用 props")
    lines.append(BOX_PROPS)
    lines.append("")
    lines.append("## 可用动画类型（animations[].type）")
    for desc in ANIMATION_CATALOG.values():
        lines.append(f"- {desc}")
    lines.append("")
    lines.append(
        "所有动画都有 target(元素 id)、start、end（秒）、easing(linear|ease_in|ease_out|ease_in_out，默认 ease_in_out)。"
    )
    return "\n".join(lines)
