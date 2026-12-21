"""公式格式识别与 LaTeX 语法检查。

与 packages/animation/src/formula.ts 保持等价：TS 渲染端与 Python 校验端用同一条规则
判断公式是 LaTeX 还是 Unicode 纯文本，保证 LLM 输出在两侧得到一致的解释。
KaTeX 的完整解析只在渲染端进行；这里做的是不依赖 KaTeX 的结构性检查
（括号配对、\\left / \\right 配对、环境配对），用于在 LLM 输出进入系统时拦截明显写坏的公式。
"""

from __future__ import annotations

import re
from typing import Any

# 含 LaTeX 命令或只有 LaTeX 才有的语法特征时按 LaTeX 处理。
_LATEX_PATTERN = re.compile(r"\\[a-zA-Z]+|\$|&|_\{|[\^]")
_LATEX_COMMAND = re.compile(r"\\[a-zA-Z]+")
_LATEX_SPACING = re.compile(r"\\[,;:! ]")
_LATEX_GROUP = re.compile(r"[{}&$^]")
# 转义的花括号 \{ \} 不参与分组配对。
_ESCAPED_BRACE = re.compile(r"\\[{}]")
_ENVIRONMENT = re.compile(r"\\(begin|end)\s*\{([^{}]*)\}")

FORMULA_FORMATS = ("latex", "unicode")


def detect_formula_format(text: str) -> str:
    return "latex" if _LATEX_PATTERN.search(text) else "unicode"


def resolve_formula_format(props: dict[str, Any]) -> str:
    """显式 format 优先；否则按内容识别。"""
    explicit = props.get("format")
    if explicit in FORMULA_FORMATS:
        return str(explicit)
    return detect_formula_format(str(props.get("text") or ""))


def latex_plain_text(text: str) -> str:
    """LaTeX 源码对应的可见文本，用于布局 lint 估算公式宽度（与 TS 的 latexPlainText 等价）。"""
    text = _ENVIRONMENT.sub("", text)
    text = _LATEX_COMMAND.sub("", text)
    text = _LATEX_SPACING.sub("", text)
    return _LATEX_GROUP.sub("", text)


def latex_syntax_error(text: str) -> str | None:
    """结构性检查 LaTeX 源码；没有问题时返回 None，否则返回可直接反馈给 LLM 的错误信息。"""
    stripped = _ESCAPED_BRACE.sub("", text)
    depth = 0
    for char in stripped:
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth < 0:
                return 'LaTeX 公式的花括号不配对：出现多余的 "}"'
    if depth > 0:
        return f'LaTeX 公式的花括号不配对：有 {depth} 个 "{{" 没有闭合'

    commands = _LATEX_COMMAND.findall(stripped)
    left_count = commands.count(r"\left")
    right_count = commands.count(r"\right")
    if left_count != right_count:
        return (
            f"LaTeX 公式的 \\left 与 \\right 必须成对出现（当前 \\left {left_count} 个、"
            f"\\right {right_count} 个）"
        )

    stack: list[str] = []
    for match in _ENVIRONMENT.finditer(stripped):
        name = match.group(2).strip()
        if match.group(1) == "begin":
            stack.append(name)
        elif not stack or stack.pop() != name:
            return f"LaTeX 公式的 \\end{{{name}}} 没有对应的 \\begin{{{name}}}"
    if stack:
        return f"LaTeX 环境 \\begin{{{stack[-1]}}} 没有闭合（缺少 \\end{{{stack[-1]}}}）"
    return None
