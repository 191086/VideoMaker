"""提供给 LLM 的组件与动画目录（与 packages/scene-dsl 的 Schema 同步维护）。"""

from __future__ import annotations

from app.core.tokens import design_tokens, resolve_tokens
from app.services import manim

ELEMENT_CATALOG: dict[str, dict] = {
    "text": {
        "desc": "文本 / 标题。",
        "props": "text(必填)、fontSize(字阶令牌名，默认 subtitle)、fontWeight(normal|medium|bold)、color(颜色令牌名)、align(left|center|right)、valign(top|middle|bottom)",
    },
    "formula": {
        "desc": "数学公式，用 KaTeX 排版。text 写 LaTeX 源码（不要加 $ 定界符），如 θ 的更新写成 \\theta \\leftarrow \\theta - \\eta \\nabla J(\\theta)。",
        "props": "text(必填，LaTeX：\\frac、x^{2}、a_{i}、\\sum、\\begin{bmatrix})、format(可选 latex|unicode，缺省按内容自动识别)、fontSize(字阶令牌名，默认 title)、color(颜色令牌名)",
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
        "desc": "柱状图：类别之间的多少对比。",
        "props": "data:[number]、labels:[string]、yMax、fill",
    },
    "line_chart": {
        "desc": "折线图：自带坐标轴，表现随时间 / 轮次 / 参数变化的趋势（损失曲线、准确率、学习率），可叠多条 series 对比。x 轴是等距的类目，不是数值坐标。",
        "props": (
            "series:[{name?, values:[number]}](1~6 条，≥2 个值，各条个数一致)、labels:[string](类目，与数值个数一致)、"
            "yMin、yMax(只给一个也可以，另一端按数据取整)、xLabel、yLabel、showPoints(默认 true)、smooth(默认 false)、"
            "stroke(不填时各条 series 自动取不同强调色)、strokeWidth"
        ),
    },
    "matrix": {
        "desc": "矩阵 / Tensor：stack 把它叠成几层来表现张量的一个维度，shape 标注各维大小。",
        "props": "values:[[number]]、stack(1~6，默认 1)、shape:[int](如 [2,3,4])、label、bracketColor",
    },
    "code": {
        "desc": "代码执行过程（PRD §5.3.6）：等宽逐行渲染 + 行号；line 是当前执行行（1-based，0 = 无高亮），由 track 驱动即为逐行执行的动画，变量状态用旁边 text 元素 + 同一 track 驱动。代码片段 ≤ 24 行。",
        "props": "code(必填，代码原文)、line(当前执行行)、label、fill(底色令牌)、color(代码文字色)",
    },
    "iou_demo": {
        "desc": "IoU交并比演示：并排叠加预测框与真实框两个矩形，高亮二者交集区域，并在下方以数值条呈现 IoU，用于目标检测中交并比概念的教学演示。",
        "props": "predX/predY/predW/predH: 预测框位置与宽高（0–1 归一化，默认 0.35/0.30/0.40/0.40），gtX/gtY/gtW/gtH: 真实框位置与宽高（0–1 归一化，默认 0.20/0.45/0.40/0.40），predLabel: 预测框标签文本（默认 预测框 Pred），gtLabel: 真实框标签文本（默认 真实框 GT），iouLabel: 底部数值条标签（默认 IoU），iouValue: 显示的 IoU 值 0–1（省略时按两框几何自动计算），intersectionOpacity: 交集填充不透明度 0–1（默认 0.35），predColor: 预测框颜色（令牌名 warning 或 #RRGGBB，默认 warning），gtColor: 真实框颜色（令牌名 success 或 #RRGGBB，默认 success），intersectionColor: 交集高亮颜色（令牌名 primary 或 #RRGGBB，默认 primary），width: 元素盒宽（默认 360），height: 元素盒高（默认 260）；动画通道：draw=边框画出与数值条生长，opacity=交集与框体淡入，text=IoU 数值滚动",
    },
    "feature_map": {
        "desc": "特征图 / 权重矩阵（PRD §5.3.3~5.3.4）：0~1 网格按值深浅着色，表达 Feature Map、Attention 权重、IoU / 置信度矩阵。focus 高亮窗口（卷积核位置）可被 track 经 focus.row / focus.col 驱动滑动。",
        "props": "values:[[0~1]]（每行等长，≤16×16）、focus:{row, col, rows, cols}、focusColor、showValues(小网格才开)、label、fill(底色令牌)",
    },
    "image": {
        "desc": "图片：媒体库引用 media://key，或绝对 URL。可在图上加标注框 / 点标记与说明文字，并让它们随讲解逐条出现。",
        "props": (
            "src(必填)、fit(contain|cover)、aspectRatio(图片宽/高，图不是元素盒的比例时填上，标注才能对准)、"
            "annotations:[{x, y, width?, height?, text, at?}]（最多 12 条；x,y 是相对图片画面的比例 0~1，"
            "给 width/height 是标注框（左上角 + 宽高），不给是以该点为中心的标记；at 是出现的秒数）、label"
        ),
    },
    "video": {
        "desc": "视频片段：Manim 数学动画，或媒体库 / 绝对 URL 的视频（例如模型推理结果）。视频在画面最底层，其它元素可以叠加在它上方。",
        "props": "manim:{template, params}(用内置模板时写这个，不写 src，系统渲染后回填)、src(已有视频时必填)、fit(contain|cover)、startAt(场景 0 秒对应视频第几秒)",
    },
}

ANIMATION_CATALOG: dict[str, str] = {
    "move": "位移：{type:'move', target, start, end, to:{x,y}}。首尾相接的多个 move 会链式衔接。",
    "scale": "缩放：{type:'scale', target, start, end, to:{scale}}，以元素中心为原点。",
    "fade_in": "淡入：{type:'fade_in', target, start, end}。start 之前元素不可见。",
    "fade_out": "淡出：{type:'fade_out', target, start, end}。",
    "highlight": "高亮：{type:'highlight', target, start, end}，在窗口内脉冲式加粗变亮。",
    "draw": "线条绘制：{type:'draw', target, start, end}，适用于曲线、箭头、坐标轴、流程图、柱状图、折线图（多条 series 依次画出）。",
    "text_change": "文本分段变化：{type:'text_change', target, start, end, steps:[{time,text}]}，只能作用于 text/formula。",
    "camera": "运动基元·镜头（PRD §5.3.8）：{type:'camera', target:'camera', start, end, view:{x,y,width,height}}。场景级推拉摇移：view 是动画结束时看到的画布区域，从上一个 camera 的终点（或全景）平滑过渡。放大关键区域再拉回全景、跟随移动的元素都用它；字幕不跟随镜头。多段 camera 首尾相接。",
    "track": "运动基元·参数追踪：{type:'track', target, start, end, from, to, driven:[{element, prop, from, to} 或 {element, prop, format, decimals}]}。一个连续参数 t 从 from 变到 to，同时驱动多个元素：数值属性（x/y/width/height/opacity 等）用 from/to 线性插值；文本用 format 模板（{t} 替换成当前值，decimals 控制小数位，元素须为 text/formula）。迭代步数同时更新公式里的参数值、曲线上的点与损失高度就用它，target 填主元素 id。",
    "morph": "运动基元·变形：{type:'morph', target, start, end, toElement}。target 元素连续变换成 toElement 的几何（x/y/width/height 线性插值），文本在进度中点切换；toElement 被 target 替代、不再单独出现。公式逐项变形、形状之间过渡用它；两者都不能是 arrow。",
}

LAYOUT_CATALOG: dict[str, dict[str, str]] = {
    "hero_statement": {
        "use": "一句核心结论 / 反直觉事实，需要大字强调。",
        "slots": "kicker?(可选小标题), headline(必填大字), sub?(可选补充说明)",
        "ids": "title, kicker?, headline, rule?, sub?",
    },
    "curve_annotation": {
        "use": "函数曲线 + 一个关键数据点的注释（损失曲线、学习率调度、激活函数等）。",
        "slots": (
            "title, chart:{points:[{x,y}], xMin,xMax,yMin,yMax, xLabel?,yLabel?}, "
            "annotation:{at:{x,y}, text}, formula?, caption?"
        ),
        "ids": "title, axes, curve, marker, annotation, annotation_arrow, formula?, caption?",
    },
    "bar_comparison": {
        "use": "类别 / 配置 / 优化器的柱状对比 + 一个关键柱子的注释。",
        "slots": (
            "title, chart:{data:[number], labels?:[string], yLabel?}, "
            "annotation:{index, text}, formula?, caption?"
        ),
        "ids": "title, chart, marker, annotation, annotation_arrow, formula?, caption?",
    },
    "pipeline": {
        "use": "多步骤流程 / 迭代闭环 / 训练流程。",
        "slots": "title, steps:[{label, detail?}](2~6 个), note?",
        "ids": "title, flow, note?",
    },
    "token_attention": {
        "use": "token / 序列元素之间的注意力或关联（Transformer、图节点、特征交互）。",
        "slots": "title, tokens:[{text, weight?}](2~8 个), focus?, note?",
        "ids": "title, token_1..token_n, focus, attn_<非 focus token 序号>, note?",
    },
}

BOX_PROPS = (
    "所有盒状元素（text/formula/bounding_box/shape/coordinate_system/function_curve/flowchart/"
    "bar_chart/line_chart/matrix/image/video）都有 x, y, width, height（画布像素，左上角），"
    "可选 stroke、fill、strokeWidth、opacity(0~1)、label、color。"
)


def token_reference() -> str:
    """设计令牌目录：直接从令牌文件生成，提示词与渲染实现不会漂移。"""
    tokens = design_tokens()
    colors = "、".join(f"{name}（{spec['label']}）" for name, spec in tokens["color"].items())
    sizes = "、".join(
        f"{name}（{spec['value']}px，{spec['label']}）" for name, spec in tokens["type"].items()
    )
    palettes = "、".join(tokens["palettes"])
    return (
        "## 设计令牌（全片风格统一由令牌保证，颜色与字号只能取自这里）\n"
        f"- 颜色：color / stroke / fill / bracketColor / canvas.background 一律填颜色令牌名，"
        f"渲染时按项目配色（{palettes}）解析，全片才会风格一致：{colors}。\n"
        "- 只有令牌表达不了的颜色才写 #RRGGBB；颜色单词、rgb() 等其他写法无效。\n"
        f"- 字号：fontSize 填字阶令牌名，会随项目的字号缩放一起变化：{sizes}。确有需要时也可以填具体像素值。\n"
        "- 间距、圆角、描边宽度与动画时长不要自己发挥：布局原型已经按令牌算好；"
        "自定义动画的时长保持简短（0.2~3 秒）。"
    )


def frame_guide(canvas: dict | None = None) -> str:
    """当前画幅的画布、安全区与分区说明（PRD §5.8.1：竖屏 1080×1920、横屏 1920×1080）。

    提示词里不写死坐标：画幅随项目的输出比例而定，竖屏与横屏各说各的。
    """
    tokens = resolve_tokens(None, canvas)
    frame = tokens["frame"]
    label = design_tokens()["frames"].get(frame, {}).get("label", "竖屏")
    canvas_width, canvas_height = tokens["canvas"]["width"], tokens["canvas"]["height"]
    left, top = tokens["safeArea"]["left"], tokens["safeArea"]["top"]
    right = canvas_width - tokens["safeArea"]["right"]
    bottom = tokens["safeArea"]["bottom"]

    def zone(name: str) -> str:
        spec = tokens["zones"][name]
        return (
            f"x {spec['x']}~{spec['x'] + spec['width']}、y {spec['y']}~{spec['y'] + spec['height']}"
        )

    return (
        f"画幅 {frame}（{label}）：画布 {canvas_width}×{canvas_height}；"
        f"安全区 x {left}~{right}、y {top}~{bottom}，所有元素的包围盒都必须完全落在安全区内；"
        f"标题区 {zone('title')}（镜头标题放这里）；正文区 {zone('body')}（主体内容放这里）；"
        f"y {bottom} 以下是字幕区，为字幕预留、必须留空。"
    )


def manim_reference() -> str:
    """内置 Manim 模板目录：由参数 Schema 生成，提示词与实际可渲染的参数不会漂移。"""
    lines = ["## Manim 数学动画模板（video 元素的 manim 字段）"]
    lines.append(
        "需要连续的数学运动（参数迭代、分布随参数变化、矩阵变换空间）时，用 video 元素 + manim 模板："
        '{type:"video", props:{x, y, width, height, manim:{template, params}}}，不写 src（系统渲染后回填）。'
        "片段是 16:9，宽高按 16:9 填（例如竖屏 880×495、横屏 1152×648），时长跟随分镜；"
        "视频在画面最底层，标题、公式放在视频区域之外（竖屏在它的上方或下方，横屏在它旁边），不要压在视频区域里。"
    )
    for item in manim.template_catalog():
        params = "、".join(
            f"{name}({spec['description'] or '参数'}；默认 {spec['default']}"
            + (f"，> {spec['exclusiveMinimum']}" if "exclusiveMinimum" in spec else "")
            + (f"，≥ {spec['minimum']}" if "minimum" in spec else "")
            + (f"，≤ {spec['maximum']}" if "maximum" in spec else "")
            + ")"
            for name, spec in item["params"].items()
        )
        lines.append(
            f"- {item['name']}：{item['description']} 参数：{params or '无'}；"
            f"时长 {item['min_duration']:g}~{item['max_duration']:g} 秒（默认 {item['default_duration']:g}）。"
        )
    return "\n".join(lines)


def dsl_reference() -> str:
    lines = ["## 布局原型（优先使用）"]
    lines.append(
        "优先输出 layout:{archetype, slots}，只填内容、不填坐标；几何（位置、字号、间距、注释落点）由渲染器计算。"
    )
    for name, meta in LAYOUT_CATALOG.items():
        lines.append(
            f"- {name}：{meta['use']} slots：{meta['slots']}；可动画的元素 id：{meta['ids']}"
        )
    lines.append("")
    lines.append("## 可用元素类型（type，仅 escape hatch 使用）")
    for name, meta in ELEMENT_CATALOG.items():
        lines.append(f"- {name}：{meta['desc']} props：{meta['props']}")
    lines.append("")
    lines.append("## 通用 props")
    lines.append(BOX_PROPS)
    lines.append("")
    lines.append(manim_reference())
    lines.append("")
    lines.append(token_reference())
    lines.append("")
    lines.append("## 可用动画类型（animations[].type）")
    for desc in ANIMATION_CATALOG.values():
        lines.append(f"- {desc}")
    lines.append("")
    lines.append(
        "所有动画都有 target(元素 id)、start、end（秒）、easing(linear|ease_in|ease_out|ease_in_out，默认 ease_in_out)；"
        '可选 at:"word:词"（把整个动画窗口平移到该词的真实语音时间，start/end 仍作为时长与找不到锚点时的回退）。'
    )
    return "\n".join(lines)
