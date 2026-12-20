"""Mock LLM：无需 API key 即可跑通「策划 → 脚本 → 分镜 → 渲染」全链路，也用于单元测试。

输出是确定性的，且刻意覆盖多种组件与动画类型，便于验证渲染链路。
"""

from __future__ import annotations

import copy
import re
from collections.abc import Sequence

from app.core.brief import guess_duration_seconds
from app.core.scene_templates import scene_template_by_key
from app.core.tokens import design_tokens, resolve_tokens
from app.services.layouts import title_element

# 默认画布（竖屏）取自设计令牌；背景用令牌名，渲染时按项目配色解析。
# 横屏项目的画布由调用方随 payload.canvas 传入，几何按画幅从令牌里取。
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


def _scene_manim(
    shot: dict, factor: float, style: dict | None = None, canvas: dict | None = None
) -> dict:
    """Manim 模板片段：video 元素带 manim，由服务端渲染后回填 src（不需要自己找视频地址）。

    几何随画幅走（令牌 layouts.manim）：竖屏时片段在标题下方、公式与说明在它下方；
    横屏时片段在左、公式与说明在右侧。标题与布局原型同一套放得下的规则：长标题退到
    小一档的字阶，盒子随之长高；按项目的样式预设解析字号（字号缩放后放不放得下要另算）。
    """
    tokens = resolve_tokens(style, canvas)
    spec = tokens["layouts"]["manim"]
    return {
        "scene_id": shot["id"],
        "title": shot["title"],
        "duration": shot["duration"],
        "canvas": dict(canvas) if canvas else dict(CANVAS),
        "elements": [
            title_element(shot["title"], tokens),
            {
                # 16:9 的片段框：视频在画面最底层，标题、公式与说明都在它外面。
                "id": "clip",
                "type": "video",
                "props": {
                    "x": spec["clip"]["x"],
                    "y": spec["clip"]["y"],
                    "width": spec["clip"]["width"],
                    "height": spec["clip"]["height"],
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
                    "x": spec["formula"]["x"],
                    "y": spec["formula"]["y"],
                    "width": spec["formula"]["width"],
                    "height": spec["formula"]["height"],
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
                    "x": spec["caption"]["x"],
                    "y": spec["caption"]["y"],
                    "width": spec["caption"]["width"],
                    "height": spec["caption"]["height"],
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


def build_mock_scene(
    shot: dict,
    index: int,
    components: Sequence[str] = (),
    style: dict | None = None,
    canvas: dict | None = None,
) -> dict:
    """分镜提示用到 video / manim 时给出 Manim 模板片段；否则按分镜序号在五个布局原型之间轮换。

    canvas 是项目的画布：横屏项目按横屏排（布局原型的几何在物化时按画幅取）。
    """
    factor = max(0.3, float(shot["duration"]) / 10.0)
    if any(component in ("video", "manim") for component in components):
        return _scene_manim(shot, factor, style, canvas)
    builder = (_layout_hero, _layout_curve, _layout_bar, _layout_pipeline, _layout_token)[index % 5]
    scene = builder(shot, factor)
    if canvas:
        scene["canvas"] = dict(canvas)
    return scene


def _mock_line_chart(scene: dict) -> tuple[dict, dict, set[str]]:
    """Mock 的「加一条折线图」：一组下降的损失曲线。

    已有内容下方放得下就接在下方；放不下时折线图成为这一镜的主画面：保留标题，
    其余元素撤掉（返回它们的 id，动画一并清掉），不叠在原有内容上。
    """
    # 正文区随场景的画幅走（竖屏 / 横屏各有一套分区）。
    tokens = resolve_tokens(None, scene.get("canvas"))
    body = tokens["zones"]["body"]
    left, top = float(body["x"]), float(body["y"])
    width = float(body["width"])
    bottom = top + float(body["height"])
    others = [
        element
        for element in scene["elements"]
        if element["id"] != "title"
        and isinstance(element.get("props"), dict)
        and "y" in element["props"]
    ]
    lowest = max(
        (
            float(element["props"]["y"]) + float(element["props"].get("height", 0))
            for element in others
        ),
        default=top,
    )
    free = bottom - lowest - float(tokens["space"]["md"])
    replaced: set[str] = set()
    chart_top, chart_height = round(lowest + float(tokens["space"]["md"])), 420
    if free < 300:
        replaced = {element["id"] for element in scene["elements"] if element["id"] != "title"}
        chart_top, chart_height = round(top), 620
    elif free < 420:
        chart_height = round(free)
    element = {
        "id": "line_chart",
        "type": "line_chart",
        "props": {
            "x": round(left),
            "y": chart_top,
            "width": round(width),
            "height": chart_height,
            "series": [
                {"name": "训练集", "values": [0.9, 0.62, 0.45, 0.36, 0.31]},
                {"name": "验证集", "values": [0.95, 0.72, 0.6, 0.55, 0.53]},
            ],
            "labels": ["1", "2", "3", "4", "5"],
            "xLabel": "epoch",
            "yLabel": "loss",
        },
    }
    end = min(2.4, max(1.2, float(scene.get("duration", 8)) * 0.4))
    animation = {"type": "draw", "target": "line_chart", "start": 0.5, "end": round(end, 2)}
    return element, animation, replaced


def _mock_edit(scene: dict, instruction: str) -> dict:
    edited = copy.deepcopy(scene)
    # 提到折线图的指令只动折线图：加一条（已有就不重复加），或者删掉。
    line_removed = False
    if "折线" in instruction:
        charts = {
            element["id"] for element in edited["elements"] if element["type"] == "line_chart"
        }
        if re.search(r"删除|去掉|移除", instruction) and charts:
            line_removed = True
            edited["elements"] = [
                element for element in edited["elements"] if element["id"] not in charts
            ]
            edited["animations"] = [
                a for a in edited.get("animations", []) if a.get("target") not in charts
            ]
        elif not charts:
            chart, animation, replaced = _mock_line_chart(edited)
            edited["elements"] = [
                *(element for element in edited["elements"] if element["id"] not in replaced),
                chart,
            ]
            edited["animations"] = [
                *(
                    animation_item
                    for animation_item in edited.get("animations", [])
                    if animation_item.get("target") not in replaced
                ),
                animation,
            ]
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
    if re.search(r"删除|去掉|移除", instruction) and not line_removed:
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


# 列表项按行认（Markdown 的 - / * 与有序编号都算）。
_LIST_ITEM = re.compile(r"^\s*(?:[-*·]|\d+[.、)])\s*(.+)$", re.MULTILINE)
_HEADING_BULLETS = re.compile(r"^\s*(?:#+\s*|[-*·]\s+|\d+[.、)]\s*)")


def _first_line(content: str) -> str:
    for line in content.splitlines():
        stripped = _HEADING_BULLETS.sub("", line).strip()
        if stripped:
            return stripped
    return ""


# 受众只能从输入里的领域词推断：机器学习相关主题默认讲给机器学习初学者，经典算法讲给算法初学者。
# 真实模型靠语义判断；这里认词，认不出就留给策划按通用技术受众处理。
_ML_TERMS = re.compile(
    r"GAE|PPO|DQN|DDPG|SAC|TD3|LLM|VLM|Transformer|Attention|BERT|GPT|CNN|RNN|LSTM|YOLO|ResNet|ViT|"
    r"梯度下降|反向传播|神经网络|深度学习|机器学习|强化学习|注意力|卷积|过拟合|损失函数|优化器|大模型",
    re.IGNORECASE,
)
_ALGORITHM_TERMS = re.compile(
    r"排序|二分|动态规划|贪心|最短路|哈希|链表|二叉树|递归|并查集|拓扑|红黑树|BFS|DFS|KMP",
    re.IGNORECASE,
)


def _mock_audience(content: str) -> str:
    if "初学" in content:
        return "初学者"
    if _ML_TERMS.search(content):
        return "机器学习初学者"
    if _ALGORITHM_TERMS.search(content):
        return "算法初学者"
    return "通用技术受众"


def _mock_topic(kind: str, content: str) -> str:
    """输入里讲的是什么。

    有 Markdown 标题取标题；明说了「讲解 X」「今天讲 X」就取 X；
    否则认输入里的领域词；再不行取第一行。
    """
    first = _first_line(content) or "算法主题"
    if kind == "formula":
        return f"公式解读：{first[:40]}"
    if kind == "code":
        defined = re.search(r"^\s*(?:def|class)\s+(\w+)", content, re.MULTILINE)
        return f"代码讲解：{defined.group(1) if defined else first[:30]}"
    heading = re.search(r"^\s{0,3}#{1,6}\s+(.+?)\s*$", content, re.MULTILINE)
    if heading:
        return heading.group(1)[:40]
    explained = re.search(
        r"(?:讲解|讲讲|讲清楚|主题是|说说|讲)\s*(.+?)(?=[（(，,。！!？?\n]|$)", content
    )
    if explained and explained.group(1).strip():
        return explained.group(1).strip()[:40]
    term = _ML_TERMS.search(content) or _ALGORITHM_TERMS.search(content)
    return (term.group(0) if term else first)[:40]


def _mock_brief(payload: dict) -> dict:
    """从输入里提取创作要求的确定性版本：只认明明白白写了的东西（时长、比例、重点、表达方式）。

    真实模型靠语义理解；这里只保证链路与字段形态，并且演示「用户已经填好的字段原样保留」。
    """
    kind = str(payload.get("kind", "topic"))
    content = str(payload.get("content", ""))
    explicit = payload.get("explicit") or {}
    topic = _mock_topic(kind, content)

    focus = [match.group(1).strip()[:120] for match in _LIST_ITEM.finditer(content)][:5]
    highlighted = re.search(r"重点(?:介绍|讲|是|说)?\s*[:：]?\s*(.+?)[，,。\n]", content)
    if highlighted:
        focus.insert(0, highlighted.group(1).strip()[:120])
    if "科普" in content:
        tone = "技术科普"
    elif kind == "code" or re.search(r"实操|教程|动手|实现", content):
        tone = "实操教程"
    elif re.search(r"深入|推导|原理|证明", content):
        tone = "深度解析"
    else:
        tone = "技术讲解"

    brief = {
        "name": topic[:20],
        "topic": topic,
        "audience": _mock_audience(content),
        "target_duration": guess_duration_seconds(content) or 60,
        "focus_points": focus,
        "tone": tone,
        "aspect_ratio": "16:9" if re.search(r"16\s*[:：]\s*9|横屏|横版", content) else "9:16",
    }
    # 用户已经填好的字段以用户为准。
    brief.update({key: value for key, value in explicit.items() if value not in (None, "", [])})
    return brief


def _mock_imported_shots(script: str) -> list[dict]:
    """已有脚本 → 分镜的确定性版本：一个段落一镜；只有一段时按行切。旁白用原文。"""
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", script) if part.strip()]
    if len(paragraphs) == 1:
        paragraphs = [line.strip() for line in script.splitlines() if line.strip()]
    shots = []
    for index, text in enumerate(paragraphs):
        seconds = len(text) / 4
        shots.append(
            {
                "title": _HEADING_BULLETS.sub("", text.splitlines()[0]).strip()[:12]
                or "未命名分镜",
                "narration": text,
                "visual": "",
                "key_message": None,
                "duration": min(15.0, max(4.0, seconds)),
                "components": ["text"],
                "transition": "fade" if index == 0 else "none",
            }
        )
    return shots


def _mock_generated_component(payload: dict) -> dict:
    """组件生成的确定性版本：固定产出「注意力权重条」组件（结构完整，供编排测试）。"""
    existing = payload.get("existing") or []
    key = "attention_bars" if "attention_bars" not in existing else "attention_bars_v2"
    return {
        "key": key,
        "label": "注意力权重条",
        "desc": "token 对之间的注意力权重条形图",
        "props_ts": (
            f"  {key}: baseProps.extend({{\n"
            "    weights: z.array(z.number().min(0).max(1)).min(2).optional(),\n"
            "    label: z.string().optional(),\n"
            "  }),"
        ),
        "python_props": (
            "class AttentionBarsProps(BoxProps):\n"
            '    """注意力权重条（mock 生成）。"""\n'
            "\n"
            "    weights: list[float] | None = Field(default=None, min_length=2)\n"
            "    label: str | None = None"
        ),
        "component_tsx": "\n".join(
            [
                'import type { ElementComponent } from "../registry";',
                "",
                'export const AttentionBars: ElementComponent<"' + key + '"> = ({',
                "  element,",
                "  state,",
                "  tokens,",
                "}) => {",
                "  const { props } = element;",
                "  const weights = (props as { weights?: number[] }).weights ?? [0.3, 0.8];",
                "  const barWidth = props.width / weights.length;",
                "  return (",
                "    <g opacity={0.35 + Math.min(Math.max(state.draw, 0), 1) * 0.65}>",
                "      {weights.map((value, index) => (",
                "        <rect",
                "          key={index}",
                "          x={index * barWidth + tokens.space.xs}",
                "          y={props.height * (1 - value)}",
                "          width={barWidth - tokens.space.xs * 2}",
                "          height={props.height * value}",
                "          fill={tokens.color.accent}",
                "          opacity={0.2 + 0.8 * value}",
                "          rx={tokens.radius.box}",
                "        />",
                "      ))}",
                "    </g>",
                "  );",
                "};",
            ]
        ),
        "catalog_props": "weights:[0~1]、label",
    }


def _mock_review(shots: list) -> dict:
    """技术内容审核的确定性版本（PRD §5.2.5）：按内容探测 + 恒定建议，覆盖三档分级。

    - 旁白 / 画面描述里出现「100%」「百分百」→ error（无依据的性能结论，阻塞生成分镜）；
    - 出现「绝对」「必然」→ warning（绝对化表达，易误导）；
    - 恒定给第一条镜头一条 suggestion，让分级呈现总有建议档可断言。
    其余脚本返回只有 suggestion 的清单——现有生成流程的测试不会被阻塞。
    """
    issues: list[dict] = []
    for shot in shots:
        index = shot.get("index")
        text = f"{shot.get('narration') or ''}{shot.get('visual') or ''}"
        if "100%" in text or "百分百" in text:
            issues.append(
                {
                    "level": "error",
                    "code": "unsupported_claim",
                    "message": "「100%」是没有依据的性能结论，模型效果需要给出处或改为量级描述",
                    "shot_index": index,
                    "quote": "100%",
                    "suggestion": "删掉绝对数值，改为「显著提升」并注明实验条件",
                }
            )
        if "绝对" in text or "必然" in text:
            issues.append(
                {
                    "level": "warning",
                    "code": "overclaim",
                    "message": "「绝对 / 必然」属于绝对化表达，算法行为总有边界条件",
                    "shot_index": index,
                    "quote": "绝对",
                    "suggestion": "改为「通常」「在实践中」，并说明不适用的边界",
                }
            )
    if shots:
        issues.append(
            {
                "level": "suggestion",
                "code": "hook",
                "message": "第一句旁白可以更快抛出问题，把钩子提前",
                "shot_index": 0,
                "quote": None,
                "suggestion": "开头先给反直觉的现象或问题，再进入概念",
            }
        )
    return {"issues": issues}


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
            # 选了内容模板（PRD §6）：outline 按模板的结构段落组织（真实模型也遵循这一约定）。
            template = payload.get("template") or {}
            narrative = payload.get("narrative") or {}
            # 叙事节拍模板（第三阶段）优先：outline 段落按节拍序列命名（谜题型 = 谜题→…→收束）。
            beats = [str(beat).split("：")[0] for beat in narrative.get("beats") or []]
            structure = (
                beats
                or [str(step) for step in template.get("structure") or []]
                or [
                    "问题引入",
                    "核心原理",
                    "过程演示",
                    "小结",
                ]
            )
            goals = {
                "问题引入": "用一个具体例子说明为什么需要该算法",
                "小结": "总结要点并给出实践建议",
            }
            if beats:
                goals = {
                    name: (f"{name}：按「{narrative.get('label')}」节拍的叙事功能组织这一段")
                    for name in structure
                }
            return {
                "title": f"{topic}：一个视频讲清楚",
                "core_points": [
                    f"{topic}要解决的核心问题是什么",
                    "关键公式与直觉解释",
                    f"一步步演示{topic}的执行过程",
                    "常见问题与调参建议",
                ],
                "outline": [
                    {
                        "title": step,
                        "goal": goals.get(step, f"{step}：围绕{topic}展开这一段的内容"),
                    }
                    for step in structure
                ],
                "target_duration": int(payload.get("target_duration") or 60),
                "narrative_logic": (
                    "先用一个直观例子说明为什么需要它，再给出核心公式与直觉解释；"
                    "随后用动画逐步演示执行过程，最后总结要点与实践建议。"
                ),
                "visual_suggestions": [
                    "问题引入：损失曲面上的小球停在半山腰，说明「为什么要往低处走」",
                    "核心原理：在坐标系上画出损失曲线，标注当前点与负梯度方向",
                    "过程演示：用 Manim 动画片段展示参数沿曲面逐步下降",
                    "小结：用一张流程图收束「初始化 → 计算梯度 → 更新 → 判断收敛」",
                ],
                "hook": (
                    "开场画面：损失曲面上的小球停在半山腰，字幕「为什么不直接走到最低点？」；"
                    "第一句话：如果损失是一个山谷，该往哪走？"
                ),
            }

        if task == "brief":
            return _mock_brief(payload)

        if task == "script_import":
            return {"shots": _mock_imported_shots(str(payload.get("script") or ""))}

        if task == "plan_section":
            # 只重写指定部分，并且和初版内容明显不同，便于在界面上看出「这一部分换了」。
            section = str(payload.get("section", ""))
            topic = str(payload.get("topic", "算法主题"))
            rewritten = {
                "title": f"{topic}：三个问题带你走通全流程",
                "core_points": [
                    f"{topic}在什么场景下非用不可",
                    "一句话说清它的核心公式",
                    f"用一个完整例子演示{topic}的每一步",
                    "学习率、初始化这些细节怎么选",
                ],
                "narrative_logic": (
                    "从三个常见困惑出发逐个解答，每个困惑配一个画面证据，"
                    "最后用一张图把全部要点串起来。"
                ),
                "outline": [
                    {"title": "困惑一", "goal": "为什么朴素做法不够用"},
                    {"title": "困惑二", "goal": "核心公式在说什么"},
                    {"title": "困惑三", "goal": "每一步具体怎么算"},
                    {"title": "串起来", "goal": "一张图回顾全部要点"},
                ],
                "visual_suggestions": [
                    "困惑一：左右对比两栏，朴素做法与改进做法的结果并排",
                    "困惑二：把公式拆成三个色块逐块高亮",
                    "串起来：一张总览流程图，逐个节点点亮",
                ],
                "hook": (
                    "开场画面：先给出一个「反直觉」的失败结果；"
                    "第一句话：这个结果为什么和直觉不一样？"
                ),
            }
            return {section: rewritten[section]}

        if task == "script":
            topic = str(payload.get("topic", "算法主题"))
            plan = payload.get("plan") or {}
            target = int(payload.get("target_duration") or 60)
            narrative = payload.get("narrative") or {}
            beats = [str(beat).split("：")[0] for beat in narrative.get("beats") or []]
            if beats:
                # 节拍模板：镜头数与节拍数一致，标题就是节拍名（测试据此断言节拍生效）。
                per = max(6, min(12, target // len(beats)))
                shots = [
                    {
                        "title": name,
                        "narration": f"{topic}的这一段讲「{name}」。",
                        "visual": "结构化示意画面",
                        "key_message": f"{name}：让观众明白这一节拍要交代的事",
                        "transition": "fade" if i == 0 else "slide",
                        "duration": per,
                        "components": ["text"],
                    }
                    for i, name in enumerate(beats)
                ]
                return {"shots": shots}
            shots = [
                (
                    "问题引入",
                    f"为什么我们需要{topic}？先看一个直观的例子。",
                    "标题 + 核心问题文本",
                    f"{topic}用来在一片参数空间里找到损失更小的点",
                    "fade",
                    8,
                    ["text"],
                ),
                (
                    "核心原理",
                    f"{topic}的核心可以用一个简洁的公式来表达。",
                    "公式 + 坐标系",
                    "每一步都沿负梯度方向更新参数",
                    "slide",
                    10,
                    ["formula", "coordinate_system"],
                ),
                (
                    "过程演示",
                    "跟随动画，看看参数是如何一步步逼近最优解的。",
                    "梯度下降的 Manim 动画片段 + 更新公式",
                    "步长（学习率）决定每一步走多远",
                    "slide",
                    12,
                    ["video", "manim", "formula"],
                ),
                (
                    "迭代流程",
                    "每一次迭代都遵循同样的流程，直到满足停止条件。",
                    "流程图",
                    "每一轮迭代：算梯度 → 更新 → 判断收敛",
                    "none",
                    10,
                    ["flowchart"],
                ),
                (
                    "效果观察",
                    "随着迭代进行，损失持续下降并逐渐收敛。",
                    "柱状图 + 矩阵",
                    "损失随迭代下降并逐渐收敛",
                    "wipe",
                    10,
                    ["bar_chart", "matrix"],
                ),
                (
                    "小结",
                    f"掌握{topic}的关键是理解更新方向与步长的权衡。",
                    "总结文本",
                    "更新方向与步长的权衡是收敛速度的关键",
                    "fade",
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
                        "key_message": key_message,
                        "transition": transition,
                        "duration": duration,
                        "components": components,
                    }
                    for title, narration, visual, key_message, transition, duration, components in (
                        shots
                    )
                ],
            }

        if task == "scene":
            shot = dict(payload["shot"])
            # 组合优先（PRD §5.4）：命中场景模板时按模板骨架输出（与真实 LLM 的套用同源可测）。
            hint = payload.get("template_hint") or {}
            template = scene_template_by_key(str(hint.get("key") or ""))
            if template is not None:
                canvas = payload.get("canvas")
                piece = template.build({}, canvas, float(shot.get("duration") or 8.0))
                scene = {
                    "scene_id": shot["id"],
                    "title": shot["title"],
                    "duration": float(payload.get("shot_duration") or shot.get("duration") or 8.0),
                    "narration_ref": shot["id"],
                    **piece,
                }
                if canvas:
                    scene["canvas"] = dict(canvas)
                return scene
            return build_mock_scene(
                shot,
                int(payload.get("index", 0)),
                [str(c) for c in payload.get("components_hint") or []],
                payload.get("style"),
                payload.get("canvas"),
            )

        if task == "publish_copy":
            plan = payload.get("plan") or {}
            topic = str(payload.get("topic", "算法主题"))
            hook = str(plan.get("hook") or "如果损失是一个山谷，该往哪走？")
            question = hook.split("？")[0].split("。")[0][:24]
            return {
                "title": f"{question}？一个视频讲清楚{topic}",
                "description": (
                    f"这条视频用动画讲清楚{topic}：先看一个直观的例子，"
                    "再解释核心公式与直觉，最后给出实践建议。"
                    "适合正在学习机器学习与深度学习的你。"
                ),
                "hashtags": ["机器学习", "深度学习", "算法", topic[:12], "人工智能"],
            }

        if task == "generate_component":
            return _mock_generated_component(payload)

        if task == "review":
            return _mock_review(payload.get("shots") or [])

        if task == "edit":
            return _mock_edit(payload["scene"], str(payload.get("instruction", "")))

        if task == "critique":
            return self._mock_critique()

        raise ValueError(f"Mock LLM 不支持的任务：{task}")
