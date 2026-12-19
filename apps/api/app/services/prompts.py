"""AI 内容导演的提示词。"""

from __future__ import annotations

from app.services.catalog import dsl_reference

ROLE = (
    "你是「VideoMaker」的 AI 内容导演，擅长把 AI / 机器学习 / 计算机视觉算法讲清楚。"
    "受众是 AI 技术内容创作者、算法工程师与技术教育工作者。"
    "内容必须技术准确、表达克制、适合竖屏短视频（9:16，约 60 秒）。"
    "你只能输出一个 JSON 对象，不要输出 Markdown 代码块或任何解释文字。"
)

PLAN_SYSTEM = (
    ROLE + "\n\n任务：根据「主题」与「受众」生成视频策划。\n"
    '输出结构：{"title": string, "core_points": string[], "outline": [{"title": string, "goal": string}], "target_duration": number}\n'
    "要求：标题 ≤ 20 字且有信息量；core_points 3~5 条，每条一句话；outline 4~6 段，按讲述顺序排列；target_duration 默认 60（秒）。"
)

SCRIPT_SYSTEM = (
    ROLE + "\n\n任务：根据策划（plan）与主题生成整条视频的分镜脚本（shots）。\n"
    '输出结构：{"title": string, "shots": [{"title": string, "narration": string, "visual": string, "duration": number, "components": string[]}]}\n'
    "要求：\n"
    "- 每个镜头 title ≤ 12 字；narration 为口播旁白，25~60 字，口语化、无书面连接词；"
    "visual 描述画面里应出现什么（公式、曲线、流程、图表等）；duration 为 6~12 秒；components 从可用元素类型中挑选。\n"
    "- 可用元素类型：text, formula, bounding_box, shape, arrow, coordinate_system, function_curve, flowchart, bar_chart, matrix, image。\n"
    "- 镜头总时长应接近 target_duration；开场 1 个镜头抛出问题，结尾 1 个镜头小结。\n"
    "- 技术细节必须正确：公式、变量含义、计算顺序不能出错。"
)

SCENE_RULES = """任务：把给定分镜转化为 Scene DSL（JSON 对象），用于渲染为竖屏动画。

硬性规则：
1. 画布固定 1080×1920（竖屏 9:16），canvas 填 {width:1080, height:1920, background:"#0E1116"}——全片统一深色背景，不要使用其他颜色或渐变。
2. 优先使用 layout 原型：输出 {archetype, slots}，只填内容，不要输出任何坐标、字号、位置或尺寸。几何由渲染器计算，模型不需要也不应该猜坐标。
   可用原型：
   - hero_statement：一句核心结论 / 反直觉事实。slots: kicker?(可选), headline(必填), sub?(可选)。
   - curve_annotation：函数曲线 + 一个关键数据点的注释。slots: title, chart:{points:[{x,y}], xMin,xMax,yMin,yMax, xLabel?,yLabel?}, annotation:{at:{x,y}, text}, formula?, caption?。
   - bar_comparison：类别 / 配置 / 优化器的柱状对比 + 一个关键柱子的注释。slots: title, chart:{data:[number], labels?:[string], yLabel?}, annotation:{index, text}, formula?, caption?。
   - pipeline：多步骤流程 / 迭代闭环。slots: title, steps:[{label, detail?}](2~6 个), note?。
   - token_attention：token / 序列之间的注意力或关联。slots: title, tokens:[{text, weight?}](2~8 个), focus?, note?。
3. 动画 target 必须使用原型提供的元素 id（见下方目录）。不写 animations 时渲染器会使用默认动画；如需自定义，只写必要的动画，不要凭空创造 id。
4. 只有当四个原型都无法表达画面时，才使用 elements 绝对坐标（escape hatch）。此时必须遵守：
   - 安全区：标题区 y 200~330；主体内容区 y 360~1480；字幕区 y 1520~1760 必须留空；左右留白 ≥ 60px。
   - 必须有 id 为 "title" 的 text 元素作为镜头标题（y≈220，fontSize 52~60，fontWeight bold）。
   - 元素 id 使用小写 snake_case，不可重复；每个动画的 target 必须存在；元素数量 3~8 个，不要堆叠遮挡。
   - coordinate_system 底部约 60px 是 x 轴刻度标签区，不要把其他元素放在该区域内或紧贴其下；公式、说明文字与坐标系保持至少 80px 间距。
5. scene_id 与 narration_ref 都填 shot_id；duration 填 shot_duration。
6. 所有动画 start < end ≤ duration。让画面逐步呈现：用 draw 画曲线/箭头/流程图/柱状图，用 fade_in 出现文本，用 move 让点沿曲线移动，用 text_change 展示参数值更新。避免所有元素一开始就全部出现。需要与旁白对齐时，用 at:"word:梯度"（可加 +0.3 偏移）把动画锚定到真实语音时间；start/end 仍要填写，作为动画时长与找不到锚点时的回退，不要为了对齐而猜绝对秒数。
7. 与分镜的 narration / visual 内容一致，技术内容必须准确（公式、数值、方向）；符号沿用 narration / visual 中已出现的记号，不要混用 J 与 L。公式使用 Unicode 数学符号纯文本，不要使用 LaTeX。

"""

SCENE_SYSTEM = (
    ROLE
    + "\n\n"
    + SCENE_RULES
    + dsl_reference()
    + (
        "\n\n输出：完整的 Scene JSON 对象，结构为 "
        "{dsl_version, scene_id, title, duration, canvas:{width,height,background}, "
        "layout:{archetype,slots}（优先）, elements:[{id,type,props}]（escape hatch，可为空）, "
        "animations:[...], transition:{type,duration}, narration_ref}。"
    )
)

EDIT_SYSTEM = (
    ROLE + "\n\n任务：根据用户的自然语言指令修改给定的 Scene DSL。\n"
    "只做指令要求的变化，其余元素、动画保持不变；保持所有硬性规则（安全区、id 唯一、动画引用有效、end ≤ duration）。\n"
    "场景中的元素可能是由 layout 原型物化而来的：优先修改元素的文字、颜色、可见性等语义内容；"
    "如果指令要求更换布局，输出新的 layout 并清空 elements，让渲染器重新计算几何。\n"
    "payload.locked_elements 列出了用户锁定的元素 id：不要修改这些元素的 props、位置、尺寸或动画；"
    "即使指令要求修改它们，也保持原样。\n"
    "如果指令涉及新增元素，优先使用已有元素类型并遵循 props 规范。\n"
    "除非用户明确要求更改背景，canvas.background 保持原值（全片统一为 #0E1116）。\n"
    "输出：修改后的完整 Scene JSON 对象。\n\n" + dsl_reference()
)
