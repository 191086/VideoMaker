"""矩阵变换：2×2 矩阵作用于整个平面——网格、单位正方形与两组基向量连续变换，矩阵数值同步展示。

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
    ORIGIN,
    RIGHT,
    UP,
    ApplyMatrix,
    FadeIn,
    FadeOut,
    Line,
    NumberPlane,
    Polygon,
    Scene,
    Text,
    Vector,
    VGroup,
)

PARAMS = json.loads(os.environ.get("VM_PARAMS", "{}"))
COLORS = json.loads(os.environ.get("VM_COLORS", "{}"))
DURATION = float(PARAMS.get("duration", 8.0))
# 行主序 [a, b; c, d]：x' = a·x + b·y，y' = c·x + d·y。
A, B, C, D = (float(v) for v in PARAMS.get("matrix", [1.5, 0.5, 0.5, 1.0]))
MATRIX = np.array([[A, B], [C, D]])

BACKGROUND = COLORS.get("background", "#0E1116")
ACCENT = COLORS.get("accent", "#34D399")
WARM = COLORS.get("warm", "#F59E0B")
MUTED = COLORS.get("muted", "#94A3B8")
GRID = COLORS.get("grid", "#475569")
TEXT = COLORS.get("text", "#F9FAFB")
SOFT = COLORS.get("soft", "#E5E7EB")

# 片段会被缩放进竖屏画布，字号按缩放后的可读性取：正文 ≥ 40（720p 下）。
BODY = 40


class Template(Scene):
    def construct(self) -> None:
        self.camera.background_color = BACKGROUND
        # NumberPlane 自带的刻度数字走 LaTeX：全部关掉，只保留网格。
        # 平面的坐标原点保持在画布中心，ApplyMatrix 以画布原点为不动点，两者才一致。
        plane = NumberPlane(
            x_range=[-5, 5, 1],
            y_range=[-3, 3, 1],
            x_length=10.0,
            y_length=6.0,
            background_line_style={
                "stroke_color": GRID,
                "stroke_width": 1.3,
                "stroke_opacity": 0.4,
            },
            faded_line_ratio=0,
            axis_config={
                "color": MUTED,
                "stroke_width": 2.5,
                "include_tip": False,
                "include_numbers": False,
            },
            x_axis_config={"include_numbers": False},
            y_axis_config={"include_numbers": False},
        ).move_to(ORIGIN)

        # 单位正方形：被矩阵映射成平行四边形，直观展示「矩阵变换整个空间」。
        unit_square = Polygon(
            plane.c2p(0, 0),
            plane.c2p(1, 0),
            plane.c2p(1, 1),
            plane.c2p(0, 1),
            color=ACCENT,
            fill_color=ACCENT,
            fill_opacity=0.2,
            stroke_width=3,
        )
        i_hat = Vector(plane.c2p(1, 0) - plane.c2p(0, 0), color=ACCENT, stroke_width=9)
        j_hat = Vector(plane.c2p(0, 1) - plane.c2p(0, 0), color=WARM, stroke_width=9)
        i_label = Text("î", color=ACCENT, font_size=BODY).next_to(i_hat.get_end(), RIGHT, buff=0.1)
        j_label = Text("ĵ", color=WARM, font_size=BODY).next_to(j_hat.get_end(), UP, buff=0.1)

        a, b, c, d = (f"{v:g}" for v in (A, B, C, D))
        rows = VGroup(
            Text(f"{a}   {b}", color=TEXT, font_size=BODY),
            Text(f"{c}   {d}", color=TEXT, font_size=BODY),
        ).arrange(DOWN, buff=0.14)
        heading = Text("A · (x, y)：矩阵作用于整个平面", color=SOFT, font_size=BODY).to_edge(
            UP, buff=0.3
        )
        rows.next_to(heading, DOWN, buff=0.3).to_edge(RIGHT, buff=0.6)
        # 方括号：两条竖线加短横，贴在两行数值的左右两侧。
        pad = 0.12
        top, bottom = rows.get_top()[1] + pad, rows.get_bottom()[1] - pad
        left, right = rows.get_left()[0] - pad, rows.get_right()[0] + pad
        tick = 0.16
        brackets = VGroup(
            Line([left + tick, top, 0], [left, top, 0], color=MUTED, stroke_width=3),
            Line([left, top, 0], [left, bottom, 0], color=MUTED, stroke_width=3),
            Line([left, bottom, 0], [left + tick, bottom, 0], color=MUTED, stroke_width=3),
            Line([right - tick, top, 0], [right, top, 0], color=MUTED, stroke_width=3),
            Line([right, top, 0], [right, bottom, 0], color=MUTED, stroke_width=3),
            Line([right, bottom, 0], [right - tick, bottom, 0], color=MUTED, stroke_width=3),
        )
        label = Text("A = ", color=SOFT, font_size=BODY).next_to(rows, LEFT, buff=0.35)
        matrix_text = VGroup(label, brackets, rows)

        intro, transform = DURATION * 0.3, DURATION * 0.56
        self.play(FadeIn(plane), run_time=intro * 0.45)
        self.play(
            FadeIn(unit_square),
            FadeIn(i_hat),
            FadeIn(j_hat),
            FadeIn(i_label),
            FadeIn(j_label),
            run_time=intro * 0.35,
        )
        self.play(FadeIn(heading), FadeIn(matrix_text), run_time=intro * 0.2)

        # 连续变换：网格、单位正方形、基向量按同一个矩阵连续变化（ApplyMatrix 在起止状态间线性插值，
        # 等价于 I → A 的连续过渡）。
        self.play(
            ApplyMatrix(MATRIX, plane),
            ApplyMatrix(MATRIX, unit_square),
            ApplyMatrix(MATRIX, i_hat),
            ApplyMatrix(MATRIX, j_hat),
            FadeOut(i_label),
            FadeOut(j_label),
            run_time=transform,
        )
        # 文字不参与几何变换（否则会被拉伸变形）：变换结束后把标签放到新的基向量末端。
        i_end = Vector(plane.c2p(A, C) - plane.c2p(0, 0), color=ACCENT, stroke_width=9).get_end()
        j_end = Vector(plane.c2p(B, D) - plane.c2p(0, 0), color=WARM, stroke_width=9).get_end()
        self.play(
            FadeIn(Text("î", color=ACCENT, font_size=BODY).next_to(i_end, RIGHT, buff=0.1)),
            FadeIn(Text("ĵ", color=WARM, font_size=BODY).next_to(j_end, UP, buff=0.1)),
            run_time=DURATION * 0.06,
        )
        # 补足到请求的时长：末尾定格在变换后的平面上。
        remaining = DURATION - self.renderer.time
        if remaining > 0.05:
            self.wait(remaining)
