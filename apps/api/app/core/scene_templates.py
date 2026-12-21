"""场景动画模板库（PRD §5.4）与组合优先检索的第一层。

模板是参数化的场景骨架：layout 原型 slots + 动画清单——几何仍由布局系统物化，
模板只决定「用什么结构表达、哪些参数在动」。导演为镜头选表达方式时按组合优先顺序：

1. 已有场景模板可直接套用 → 套用并替换参数（`match_template` 检索，进 payload.template_hint）；
2. 已有组件与布局原型可以组合表达 → 生成 Scene DSL（现有路径）；
3. 都无法表达才自由生成（escape hatch）。

新增模板 = 在 `SCENE_TEMPLATES` 登记一个构建函数（关键词 + 参数说明 + build），
`catalog.token_reference()` 式的自动跟随不需要——提示词侧由 payload.template_hint 按镜头携带。
build 只产出 layout / animations（可能含 target 指向布局物化元素的动画），画布与画幅几何
交给布局系统；动画的 start/end 按 duration 比例换算，保证任何镜头时长都成立。
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass(frozen=True)
class SceneTemplate:
    """一个可套用的场景模板：检索关键词 + 参数说明 + 参数化构建。"""

    key: str
    title: str
    use: str
    keywords: tuple[str, ...]
    params_help: str
    build: Callable[[dict, dict | None, float], dict] = field(repr=False, compare=False)


def _theta_path(start: float, lr: float, steps: int) -> list[float]:
    """一维抛物线 J(θ)=θ² 的梯度下降轨迹：θ ← θ - lr·2θ。"""
    path = [start]
    theta = start
    for _ in range(steps - 1):
        theta = theta - lr * 2 * theta
        path.append(theta)
    return path


def _sample_curve(fn, x_min: float, x_max: float, count: int) -> list[dict]:
    step = (x_max - x_min) / (count - 1)
    return [
        {"x": round(x_min + i * step, 4), "y": round(fn(x_min + i * step), 4)} for i in range(count)
    ]


def build_gradient_descent_curve(params: dict, canvas: dict | None, duration: float = 8.0) -> dict:
    """梯度下降演示（PRD §5.4 动画模板库的第一项，阶段二验收版式）。

    迭代步数 t 同时驱动注解的参数值（θ 线性近似轨迹）与字幕步数；镜头在迭代中段
    推近曲线（camera 视窗按画布比例算，不需要物化后的像素几何），收尾拉回全景——
    「公式中的参数值、曲线上的点与损失曲线同步变化 + 镜头跟随」由同一组动画承载。
    """
    steps = max(3, min(int(params.get("steps") or 8), 20))
    lr = float(params.get("lr") or 0.3)
    start = float(params.get("start_x") or -2.4)
    title = str(params.get("title") or "梯度下降：沿负梯度走向谷底")
    path = _theta_path(start, lr, steps)
    end = path[-1]
    duration = max(duration, 4.0)
    draw_end = round(duration * 0.3, 2)
    walk_start = draw_end
    walk_end = round(duration * 0.78, 2)
    pull_back = round(duration * 0.78, 2)
    width = float(canvas.get("width") or 1080) if canvas else 1080.0
    height = float(canvas.get("height") or 1920) if canvas else 1920.0
    # 视窗按画布比例取曲线所在的主体区域：布局把图表放在正文区，中段放大到约一半画幅。
    zoom_view = {
        "x": round(width * 0.2, 1),
        "y": round(height * 0.22, 1),
        "width": round(width * 0.6, 1),
        "height": round(height * 0.5, 1),
    }
    return {
        "layout": {
            "archetype": "curve_annotation",
            "slots": {
                "title": title,
                "chart": {
                    "points": _sample_curve(lambda x: x * x, -3.0, 3.0, 25),
                    "xMin": -3.0,
                    "xMax": 3.0,
                    "yMin": 0.0,
                    "yMax": 9.0,
                    "xLabel": "θ",
                    "yLabel": "J(θ)",
                },
                "annotation": {
                    "at": {"x": round(end, 3), "y": round(end * end, 3)},
                    "text": f"θ = {end:.2f}",
                },
                "formula": (
                    "J(\\theta) = \\theta^{2},"
                    "\\quad \\theta \\leftarrow \\theta - \\eta\\,\\nabla J(\\theta)"
                ),
                "caption": f"学习率 η = {lr:g}，{steps} 步走到谷底",
            },
        },
        "animations": [
            {
                "type": "draw",
                "target": "curve",
                "start": round(duration * 0.04, 2),
                "end": draw_end,
            },
            {
                "type": "fade_in",
                "target": "formula",
                "start": draw_end,
                "end": round(duration * 0.4, 2),
            },
            # 迭代节拍（运动基元 track，PRD §5.3.8）：字幕数步数、注解显示当前 θ 值
            # （θ 轨迹线性近似）——同一时间窗的两个参数各自线性推进，画面同步更新。
            # 曲线上的点（marker）的像素坐标在布局物化时才确定，沿曲线的精确运动
            # 留给原型的动画槽位。
            {
                "type": "track",
                "target": "caption",
                "start": walk_start,
                "end": walk_end,
                "easing": "linear",
                "from": 1,
                "to": steps,
                "driven": [
                    {
                        "element": "caption",
                        "prop": "text",
                        "format": f"θ 从 {start:g} 出发，第 {{t}} 步（共 {steps} 步）",
                        "decimals": 0,
                    },
                ],
            },
            {
                "type": "track",
                "target": "annotation",
                "start": walk_start,
                "end": walk_end,
                "easing": "linear",
                "from": start,
                "to": end,
                "driven": [
                    {"element": "annotation", "prop": "text", "format": "θ = {t}", "decimals": 2},
                ],
            },
            # 镜头跟随：迭代中段推近曲线所在的主体区域，收尾拉回全景（camera 基元）。
            {
                "type": "camera",
                "target": "camera",
                "start": walk_start,
                "end": walk_end,
                "easing": "ease_in_out",
                "view": zoom_view,
            },
            {
                "type": "camera",
                "target": "camera",
                "start": pull_back,
                "end": round(duration * 0.96, 2),
                "easing": "ease_in_out",
                "view": {"x": 0, "y": 0, "width": width, "height": height},
            },
        ],
    }


def _normal_pdf(mu: float, sigma: float):
    return lambda x: (
        math.exp(-((x - mu) ** 2) / (2 * sigma * sigma)) / (sigma * math.sqrt(2 * math.pi))
    )


def build_normal_distribution_curve(
    params: dict, canvas: dict | None, duration: float = 8.0
) -> dict:
    """概率分布演示：正态曲线 + 均值 / 方差标注 + 公式。"""
    mu = float(params.get("mu") or 0.0)
    sigma = max(0.3, min(float(params.get("sigma") or 1.0), 3.0))
    title = str(params.get("title") or "正态分布：均值定中心，方差定胖瘦")
    pdf = _normal_pdf(mu, sigma)
    duration = max(duration, 4.0)
    return {
        "layout": {
            "archetype": "curve_annotation",
            "slots": {
                "title": title,
                "chart": {
                    "points": _sample_curve(pdf, mu - 4 * sigma, mu + 4 * sigma, 29),
                    "xMin": round(mu - 4 * sigma, 3),
                    "xMax": round(mu + 4 * sigma, 3),
                    "yMin": 0.0,
                    "yMax": round(pdf(mu) * 1.15, 4),
                    "xLabel": "x",
                    "yLabel": "f(x)",
                },
                "annotation": {
                    "at": {"x": mu, "y": round(pdf(mu), 4)},
                    "text": f"μ = {mu:g}，σ = {sigma:g}",
                },
                "formula": (
                    "f(x) = \\frac{1}{\\sigma\\sqrt{2\\pi}}"
                    "\\,e^{-\\frac{(x-\\mu)^{2}}{2\\sigma^{2}}}"
                ),
                "caption": "均值 μ 决定中心位置，方差 σ² 决定分布的胖瘦",
            },
        },
        "animations": [
            {
                "type": "draw",
                "target": "curve",
                "start": round(duration * 0.04, 2),
                "end": round(duration * 0.5, 2),
            },
            {
                "type": "fade_in",
                "target": "formula",
                "start": round(duration * 0.5, 2),
                "end": round(duration * 0.62, 2),
            },
            {
                "type": "highlight",
                "target": "annotation",
                "start": round(duration * 0.62, 2),
                "end": round(duration * 0.85, 2),
            },
        ],
    }


SCENE_TEMPLATES: dict[str, SceneTemplate] = {
    template.key: template
    for template in (
        SceneTemplate(
            key="gradient_descent_curve",
            title="梯度下降演示",
            use=(
                "讲「梯度下降 / 参数更新 / 损失曲线迭代优化」的镜头：一维抛物线损失曲面上的迭代轨迹"
            ),
            keywords=(
                "梯度下降",
                "损失曲线",
                "参数更新",
                "迭代优化",
                "学习率",
                "gradient descent",
                "learning rate",
                "loss curve",
                "loss surface",
            ),
            params_help=(
                "steps(迭代步数, 3~20, 默认 8)、lr(学习率, 默认 0.3)、"
                "start_x(起始位置, 默认 -2.4)、title"
            ),
            build=build_gradient_descent_curve,
        ),
        SceneTemplate(
            key="normal_distribution_curve",
            title="概率分布演示",
            use=("讲「概率分布 / 正态分布 / 高斯 / 均值方差」的镜头：正态密度曲线 + 均值方差标注"),
            keywords=(
                "概率分布",
                "正态分布",
                "高斯分布",
                "均值",
                "方差",
                "标准差",
                "高斯噪声",
                "normal distribution",
                "gaussian",
                "probability density",
            ),
            params_help="mu(均值, 默认 0)、sigma(标准差, 0.3~3, 默认 1)、title",
            build=build_normal_distribution_curve,
        ),
    )
}


def scene_template_by_key(key: str) -> SceneTemplate | None:
    return SCENE_TEMPLATES.get(key)


def match_template(shot: dict) -> SceneTemplate | None:
    """按镜头文本检索场景模板：标题 / 知识点 / 画面描述 / 旁白与组件提示的关键词命中计分。

    至少命中 2 个关键词才提示（payload.template_hint 是「优先套用」的建议，不是强制——
    模板表达不了镜头内容时导演仍走组件组合路径）。
    """
    texts = [
        str(shot.get("title") or ""),
        str(shot.get("key_message") or ""),
        str(shot.get("visual") or ""),
        str(shot.get("narration") or "")[:240],
        " ".join(str(item) for item in shot.get("components") or []),
    ]
    text = " ".join(texts).lower()
    best: SceneTemplate | None = None
    best_score = 0
    for template in SCENE_TEMPLATES.values():
        score = sum(1 for keyword in template.keywords if keyword.lower() in text)
        if score > best_score:
            best = template
            best_score = score
    return best if best_score >= 2 else None


def template_hint_payload(template: SceneTemplate) -> dict:
    """进 payload.template_hint 的说明：给导演的套用指引（参数由导演按镜头填）。"""
    return {
        "key": template.key,
        "title": template.title,
        "use": template.use,
        "params_help": template.params_help,
    }
