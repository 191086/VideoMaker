"""导出前检查（PRD §5.8.4）：导出前把可静态发现的问题列出来，让用户先修再导。

检查是纯逻辑（吃分镜数据输出问题清单，无 I/O）：空白场景、元素越出画布、文字溢出、
公式显示异常（LaTeX 配对）、音频缺失、字幕越界与场景时长异常。失败任务残留由服务层
附带（需要查库）。运动突变与音画不同步依赖逐帧分析，属第二阶段的视觉自检升级。

error 表示导出一定出问题（空白场景会被导出拒绝）；warning 表示成片质量风险，用户可
以自行判断仍然导出——系统不强制阻塞，但把问题提前摆出来。
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from app.core.formula import resolve_formula_format
from app.services.layouts import measure_em

MAX_SHOT_DURATION = 120.0


@dataclass
class CheckIssue:
    """一条导出前检查结果：error 一定要修，warning 由用户自行取舍。"""

    level: str
    code: str
    message: str
    shot_id: str | None = None
    shot_title: str | None = None

    def as_dict(self) -> dict:
        return {
            "level": self.level,
            "code": self.code,
            "message": self.message,
            "shotId": self.shot_id,
            "shotTitle": self.shot_title,
        }


# LaTeX 的成对结构：\begin{env} / \end{env} 与 \left / \right。不配对在 KaTeX 里会渲染失败。
_BEGIN_END = re.compile(r"\\begin\{(\w+)\}")
_END_END = re.compile(r"\\end\{(\w+)\}")
# 单独出现的 & 与 \\ 在非矩阵环境里是排版记号误用；这里不查（KaTeX 能容忍），只查配对结构。


def latex_issues(text: str) -> list[str]:
    r"""LaTeX 公式的基础配对检查（语法级）：环境与 \left/\right 必须成对。"""
    problems: list[str] = []
    begins = _BEGIN_END.findall(text)
    ends = _END_END.findall(text)
    if len(begins) != len(ends) or sorted(begins) != sorted(ends):
        problems.append("LaTeX 环境的 \\begin 与 \\end 不配对")
    # \left / \right 用命令边界匹配：\leftarrow 这类以 left 开头的命令不算。
    lefts = len(re.findall(r"\\left(?![a-zA-Z])", text))
    rights = len(re.findall(r"\\right(?![a-zA-Z])", text))
    if lefts != rights:
        problems.append(r"LaTeX 的 \left 与 \right 不配对")
    if text.count("{") != text.count("}"):
        problems.append("LaTeX 花括号不配对")
    return problems


@dataclass
class ShotSnapshot:
    """导出检查看到的分镜快照（服务层从 ORM / 已载入数据组装）。"""

    id: str
    title: str
    duration: float
    narration: str
    has_audio: bool
    scene: dict | None
    subtitles: list[dict] = field(default_factory=list)

    @classmethod
    def from_shot(cls, shot) -> ShotSnapshot:
        return cls(
            id=shot.id,
            title=shot.title,
            duration=float(shot.duration or 0),
            narration=shot.narration or "",
            has_audio=bool(shot.audio_key),
            scene=shot.scene,
            subtitles=shot.subtitles or [],
        )


def run_export_checks(shots: list[ShotSnapshot]) -> list[CheckIssue]:
    """按 PRD §5.8.4 的可静态子集逐镜检查，返回按严重程度排列的问题清单。"""
    issues: list[CheckIssue] = []

    def add(level: str, code: str, message: str, shot: ShotSnapshot | None = None) -> None:
        issues.append(
            CheckIssue(
                level=level,
                code=code,
                message=message,
                shot_id=shot.id if shot else None,
                shot_title=shot.title if shot else None,
            )
        )

    for shot in shots:
        scene = shot.scene or {}
        elements = scene.get("elements") or []
        if shot.scene is None or shot.scene.get("dsl_status_hint") == "none" or not elements:
            add("error", "empty_scene", "没有生成好的场景（空白场景），请先生成分镜场景", shot)

        canvas = scene.get("canvas") or {}
        width, height = float(canvas.get("width") or 0), float(canvas.get("height") or 0)

        # 元素越出画布：包围盒（箭头取两端点）四条边都要在画布内。
        for element in elements:
            props = element.get("props") or {}
            element_id = element.get("id")
            if element.get("type") == "arrow":
                xs = (float(props.get("x1", 0)), float(props.get("x2", 0)))
                ys = (float(props.get("y1", 0)), float(props.get("y2", 0)))
            else:
                x, y = float(props.get("x", 0)), float(props.get("y", 0))
                xs = (x, x + float(props.get("width", 0)))
                ys = (y, y + float(props.get("height", 0)))
            if (
                width > 0
                and (min(xs) < -1 or max(xs) > width + 1)
                or height > 0
                and (min(ys) < -1 or max(ys) > height + 1)
            ):
                add(
                    "warning",
                    "element_out_of_canvas",
                    f'元素 "{element_id}" 越出画布（导出时会被裁掉）',
                    shot,
                )

        # 文字溢出：按字符宽度估算行数，需要的高度超过容器 30% 判溢出（与布局 lint 同口径）。
        # fontSize 可能是字阶令牌名（渲染时解析）：按未缩放的基础字阶估算；数字才直接用。
        from app.core.tokens import resolve_tokens

        base_sizes = resolve_tokens(scene.get("style"))
        for element in elements:
            if element.get("type") not in ("text", "formula"):
                continue
            props = element.get("props") or {}
            font_size = props.get("fontSize")
            font_size = (
                base_sizes["type"].get(font_size, base_sizes["type"]["body"])
                if isinstance(font_size, str)
                else float(font_size or 32)
            )
            text = str(props.get("text") or "")
            box_width = max(1.0, float(props.get("width") or 1))
            box_height = float(props.get("height") or 0)
            if box_height <= 0:
                continue
            if element.get("type") == "text":
                lines = max(1, math.ceil(measure_em(text) * font_size / box_width))
                needed = lines * font_size * 1.3
                if needed > box_height * 1.3:
                    add(
                        "warning",
                        "text_overflow",
                        f'文本 "{element.get("id")}" 预计需要 {needed:.0f}px 高度，'
                        f"超过容器 {box_height:.0f}px",
                        shot,
                    )

        # 公式显示异常：LaTeX 格式的公式做配对检查。
        for element in elements:
            if element.get("type") != "formula":
                continue
            props = element.get("props") or {}
            if resolve_formula_format(props) != "latex":
                continue
            for problem in latex_issues(str(props.get("text") or "")):
                add(
                    "warning",
                    "formula_error",
                    f'公式 "{element.get("id")}" {problem}，导出会渲染失败或排版错误',
                    shot,
                )

        # 音频缺失：有旁白但没有配音（导出会现场合成，第一次导出会明显变慢）。
        if shot.narration.strip() and not shot.has_audio:
            add(
                "warning",
                "narration_without_audio",
                "有旁白但没有配音，导出时会现场合成（首次导出变慢）",
                shot,
            )

        # 字幕越界：时间超出场景范围或起止倒挂。
        for index, cue in enumerate(shot.subtitles):
            start, end = float(cue.get("start") or 0), float(cue.get("end") or 0)
            if end <= start:
                add(
                    "warning",
                    "subtitle_invalid",
                    f"第 {index + 1} 条字幕的结束时间不晚于开始时间",
                    shot,
                )
            elif shot.duration > 0 and end > shot.duration + 0.05:
                add(
                    "warning", "subtitle_out_of_range", f"第 {index + 1} 条字幕超出了分镜时长", shot
                )

        # 场景时长异常。
        if shot.duration <= 0:
            add("error", "invalid_duration", "分镜时长为 0，无法渲染", shot)
        elif shot.duration > MAX_SHOT_DURATION:
            add(
                "warning",
                "long_duration",
                f"分镜时长 {shot.duration:.0f} 秒，超过单镜上限 {MAX_SHOT_DURATION:.0f} 秒",
                shot,
            )

    return issues
