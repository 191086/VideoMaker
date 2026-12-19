"""梯度下降：参数点沿一维损失曲线逐步走向低谷，每一步展示当前参数值与梯度方向。

参数经环境变量 VM_PARAMS（JSON）传入，颜色经 VM_COLORS（JSON，来自设计令牌）传入。
由 app/services/manim.py 在隔离子进程里渲染；不要在 API 进程内直接 import 本文件。
模板只用 Text（Pango）排版文字，不依赖 LaTeX。
"""

import json
import os

import numpy as np
from manim import (
    DOWN,
    LEFT,
    RIGHT,
    UP,
    UR,
    Axes,
    Create,
    Dot,
    FadeIn,
    Line,
    Scene,
    Text,
    ValueTracker,
    VGroup,
    VMobject,
    always_redraw,
)

PARAMS = json.loads(os.environ.get("VM_PARAMS", "{}"))
COLORS = json.loads(os.environ.get("VM_COLORS", "{}"))
DURATION = float(PARAMS.get("duration", 8.0))
LEARNING_RATE = float(PARAMS.get("learning_rate", 0.12))
STEPS = int(PARAMS.get("steps", 8))
START_X = float(PARAMS.get("start_x", -2.8))

BACKGROUND = COLORS.get("background", "#0E1116")
ACCENT = COLORS.get("accent", "#34D399")
WARM = COLORS.get("warm", "#F59E0B")
MUTED = COLORS.get("muted", "#94A3B8")
GRID = COLORS.get("grid", "#475569")
TEXT = COLORS.get("text", "#F9FAFB")
SOFT = COLORS.get("soft", "#E5E7EB")
DANGER = COLORS.get("danger", "#F87171")

# 片段会被缩放进竖屏画布，字号按缩放后的可读性取：正文 ≥ 40、刻度 ≥ 30（720p 下）。
BODY, TICK = 40, 30


def loss(x: float) -> float:
    """一维损失：碗形叠加轻微起伏，下降过程既有坡度也有小平台，且存在多个局部极小。"""
    return 0.3 * x**2 + 1.05 * np.sin(1.6 * x) + 1.0


def grad(x: float) -> float:
    return 0.6 * x + 1.68 * np.cos(1.6 * x)


def tangent_segment(axes: Axes, x: float, opacity: float) -> Line:
    """当前位置的切线段：展示梯度方向；透明度决定它此刻是否可见。"""
    slope = grad(x)
    x0, x1 = x - 0.45, x + 0.45
    return Line(
        axes.c2p(x0, loss(x) + slope * (x0 - x)),
        axes.c2p(x1, loss(x) + slope * (x1 - x)),
        color=DANGER,
        stroke_width=5,
        stroke_opacity=opacity,
    )


class Template(Scene):
    def construct(self) -> None:
        self.camera.background_color = BACKGROUND
        # 刻度数字全部用 Text 手写：Manim 自带的刻度标签走 LaTeX，模板不依赖 LaTeX。
        axes = Axes(
            x_range=[-4, 4, 1],
            y_range=[0, 6, 1],
            x_length=11.0,
            y_length=4.2,
            axis_config={
                "color": GRID,
                "stroke_width": 2,
                "include_tip": True,
                "include_numbers": False,
            },
            x_axis_config={"include_numbers": False},
            y_axis_config={"include_numbers": False},
            tips=True,
        ).to_edge(DOWN, buff=0.7)
        curve = VMobject(color=ACCENT, stroke_width=6).set_points_smoothly(
            [axes.c2p(x, loss(x)) for x in np.linspace(-3.7, 3.7, 220)]
        )
        labels = VGroup(
            Text("θ", color=MUTED, font_size=BODY).next_to(axes.x_axis.get_end(), RIGHT, buff=0.15),
            Text("J(θ)", color=MUTED, font_size=BODY).next_to(axes.y_axis.get_end(), UP, buff=0.15),
            *(
                Text(str(v), color=MUTED, font_size=TICK).next_to(axes.c2p(v, 0), DOWN, buff=0.15)
                for v in (-4, -2, 2, 4)
            ),
            *(
                Text(str(v), color=MUTED, font_size=TICK).next_to(axes.c2p(-4, v), LEFT, buff=0.15)
                for v in (2, 4, 6)
            ),
        )
        rule = Text(
            f"θ ← θ − η · ∇J(θ)      η = {LEARNING_RATE:g}", color=SOFT, font_size=BODY
        ).to_edge(UP, buff=0.4)

        # 参数 θ 由 tracker 驱动：点、数值、切线都是它的派生量，随 θ 一起连续变化。
        theta = ValueTracker(START_X)
        # 切线是否可见也由 tracker 驱动：always_redraw 每帧重建切线，
        # 普通的 FadeIn / FadeOut 会被重建覆盖。
        tangent_alpha = ValueTracker(0.0)

        def at_curve():
            return axes.c2p(theta.get_value(), loss(theta.get_value()))

        dot = always_redraw(lambda: Dot(at_curve(), color=WARM, radius=0.13))
        value = always_redraw(
            lambda: Text(f"θ = {theta.get_value():.2f}", color=TEXT, font_size=BODY).next_to(
                at_curve(), UR, buff=0.22
            )
        )
        tangent = always_redraw(
            lambda: tangent_segment(axes, theta.get_value(), tangent_alpha.get_value())
        )
        trail = VGroup()

        intro, draw, step_share = DURATION * 0.14, DURATION * 0.2, DURATION * 0.62
        self.play(FadeIn(axes), FadeIn(labels), run_time=intro)
        self.play(Create(curve), FadeIn(rule), run_time=draw)
        self.add(dot, value, trail)

        step_time = step_share / max(1, STEPS)
        x = START_X
        self.add(tangent)
        for _ in range(STEPS):
            # 每一步：先亮出当前位置的梯度方向，再沿负梯度移动，最后收起切线。
            self.play(tangent_alpha.animate.set_value(1.0), run_time=step_time * 0.2)
            x = x - LEARNING_RATE * grad(x)
            # 梯度下降的一步：θ 沿负梯度方向移动，点、数值、切线同步连续变化。
            self.play(theta.animate.set_value(x), run_time=step_time * 0.65)
            self.play(tangent_alpha.animate.set_value(0.0), run_time=step_time * 0.15)
            trail.add(Dot(axes.c2p(x, loss(x)), color=MUTED, radius=0.06))
        # 补足到请求的时长：片段至少要覆盖场景里从 startAt 起的那一段，末尾定格在收敛结果上。
        remaining = DURATION - self.renderer.time
        if remaining > 0.05:
            self.wait(remaining)
