"""高斯分布：标准正态曲线先平移到均值 μ、再伸缩到标准差 σ，阴影标出 μ±σ 区间。

参数经环境变量 VM_PARAMS（JSON）传入，颜色经 VM_COLORS（JSON，来自设计令牌）传入。
由 app/services/manim.py 在隔离子进程里渲染；不要在 API 进程内直接 import 本文件。
模板只用 Text（Pango）排版文字，不依赖 LaTeX。
"""

import json
import os

import numpy as np
from manim import (
    DOWN,
    UP,
    Axes,
    Create,
    Dot,
    FadeIn,
    Line,
    Polygon,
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
MU = float(PARAMS.get("mu", 0.0))
SIGMA = float(PARAMS.get("sigma", 1.0))
SHOW_AREA = bool(PARAMS.get("show_area", True))

BACKGROUND = COLORS.get("background", "#0E1116")
ACCENT = COLORS.get("accent", "#34D399")
WARM = COLORS.get("warm", "#F59E0B")
MUTED = COLORS.get("muted", "#94A3B8")
GRID = COLORS.get("grid", "#475569")
TEXT = COLORS.get("text", "#F9FAFB")
SOFT = COLORS.get("soft", "#E5E7EB")
BLUE = COLORS.get("blue", "#60A5FA")

# 片段会被缩放进竖屏画布，字号按缩放后的可读性取：正文 ≥ 40、刻度 ≥ 30（720p 下）。
BODY, TICK = 40, 30
X_MIN, X_MAX = -4.0, 4.0


def density(x: float, mu: float, sigma: float) -> float:
    return float(np.exp(-((x - mu) ** 2) / (2 * sigma**2)) / (sigma * np.sqrt(2 * np.pi)))


class Template(Scene):
    def construct(self) -> None:
        self.camera.background_color = BACKGROUND
        # 刻度数字全部用 Text 手写：Manim 自带的刻度标签走 LaTeX，模板不依赖 LaTeX。
        axes = Axes(
            x_range=[X_MIN - 0.5, X_MAX + 0.5, 1],
            y_range=[0, 1.3, 0.25],
            x_length=11.0,
            y_length=4.4,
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
        ticks = VGroup(
            *(
                Text(str(v), color=MUTED, font_size=TICK).next_to(axes.c2p(v, 0), DOWN, buff=0.15)
                for v in range(int(X_MIN), int(X_MAX) + 1, 2)
            )
        )
        # 标准正态 N(0, 1)：作为参照一直留在画面上（虚线）。
        reference = VMobject(color=MUTED, stroke_width=3, stroke_opacity=0.55).set_points_smoothly(
            [axes.c2p(x, density(x, 0.0, 1.0)) for x in np.linspace(X_MIN, X_MAX, 220)]
        )
        reference.set_stroke(opacity=0.55)

        # μ 与 σ 都由 tracker 驱动：曲线、区间、阴影、标记是它们的派生量。
        mu = ValueTracker(0.0)
        sigma = ValueTracker(1.0)

        def xs() -> np.ndarray:
            return np.linspace(X_MIN, X_MAX, 220)

        def curve() -> VMobject:
            m, s = mu.get_value(), max(0.05, sigma.get_value())
            return VMobject(color=ACCENT, stroke_width=6).set_points_smoothly(
                [axes.c2p(x, density(x, m, s)) for x in xs()]
            )

        def band() -> Polygon:
            m, s = mu.get_value(), max(0.05, sigma.get_value())
            grid = np.linspace(m - s, m + s, 80)
            points = [axes.c2p(x, density(x, m, s)) for x in grid]
            points += [axes.c2p(grid[-1], 0), axes.c2p(grid[0], 0)]
            return Polygon(
                *points, color=ACCENT, fill_color=ACCENT, fill_opacity=0.22, stroke_width=0
            )

        def mu_line() -> Line:
            m = mu.get_value()
            return Line(
                axes.c2p(m, 0),
                axes.c2p(m, density(m, m, max(0.05, sigma.get_value())) + 0.04),
                color=WARM,
                stroke_width=4,
            )

        def mu_dot() -> Dot:
            m = mu.get_value()
            return Dot(
                axes.c2p(m, density(m, m, max(0.05, sigma.get_value()))), color=WARM, radius=0.12
            )

        def caption() -> Text:
            return Text(
                f"N(μ, σ²)      μ = {mu.get_value():.2f}      σ = {sigma.get_value():.2f}",
                color=SOFT,
                font_size=BODY,
            ).to_edge(UP, buff=0.4)

        def mu_label() -> Text:
            return Text("μ", color=WARM, font_size=BODY).next_to(
                axes.c2p(mu.get_value(), 0), DOWN, buff=0.55
            )

        def sigma_brace() -> Line:
            m, s = mu.get_value(), max(0.05, sigma.get_value())
            y = 0.08
            return Line(axes.c2p(m, y), axes.c2p(m + s, y), color=BLUE, stroke_width=6).set_stroke(
                opacity=0.9
            )

        area = always_redraw(band)
        band_line = always_redraw(curve)
        center_line = always_redraw(mu_line)
        center_dot = always_redraw(mu_dot)
        label_mu = always_redraw(mu_label)
        brace = always_redraw(sigma_brace)
        title = always_redraw(caption)

        # 各阶段时间之和不超过请求时长，末尾用 wait 补足。
        intro, draw_ref, shift, stretch = (
            DURATION * 0.12,
            DURATION * 0.1,
            DURATION * 0.3,
            DURATION * 0.34,
        )
        self.play(FadeIn(axes), FadeIn(ticks), run_time=intro)
        self.play(Create(reference), run_time=draw_ref)
        self.add(band_line, area, center_line, center_dot, label_mu, brace, title)
        self.play(FadeIn(band_line), FadeIn(title), run_time=DURATION * 0.06)

        # 第一步：均值从 0 平移到 μ——整条曲线连同区间、标记一起连续移动。
        self.play(mu.animate.set_value(MU), run_time=shift)
        # 第二步：标准差从 1 伸缩到 σ——曲线变高变窄或变矮变宽，阴影区同步伸缩。
        self.play(sigma.animate.set_value(SIGMA), run_time=stretch)
        if SHOW_AREA:
            note = Text("μ ± σ 内约 68%", color=BLUE, font_size=BODY).to_edge(UP, buff=1.25)
            self.play(FadeIn(note), run_time=DURATION * 0.06)
        # 补足到请求的时长：末尾定格在目标分布上。
        remaining = DURATION - self.renderer.time
        if remaining > 0.05:
            self.wait(remaining)
