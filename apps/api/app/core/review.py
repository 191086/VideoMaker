"""技术内容审核（PRD §5.2.5）：审核问题结构与 LLM 输出的规范化（纯逻辑，无 I/O）。

AI 导演生成脚本之后、生成分镜场景之前，用一次 LLM 调用对脚本做技术检查（算法概念、
公式与变量、执行顺序、代码与文字一致、误导表达、无依据的性能结论）。结果分三级：

- error：明确的技术错误——生成分镜前必须修复，或由用户确认忽略（409 阻止生成）；
- warning：可能不准确或易误导的表达——提示重点复核，不阻塞；
- suggestion：表达优化建议，不影响流程。

规范化是唯一入口：LLM 输出的 level 不可信（白名单之外降级为 warning，宁多提示不乱阻塞）、
message 为空的问题丢弃、shot_index 越界归 None、长文本截断——下游（409 响应、前端分级
呈现）拿到的结构因此稳定。
"""

from __future__ import annotations

from dataclasses import dataclass

# 分级白名单：unknown level 一律降为 warning（PRD 的三档；错误级必须可信才能用于门禁）。
LEVELS = ("error", "warning", "suggestion")

MAX_MESSAGE = 300
MAX_QUOTE = 200
MAX_SUGGESTION = 300


@dataclass
class ReviewIssue:
    """一条技术内容审核结果：level 决定它是否阻塞生成分镜。"""

    level: str
    code: str
    message: str
    shot_index: int | None = None
    quote: str | None = None
    suggestion: str | None = None

    def as_dict(self) -> dict:
        return {
            "level": self.level,
            "code": self.code,
            "message": self.message,
            "shotIndex": self.shot_index,
            "quote": self.quote,
            "suggestion": self.suggestion,
        }


def normalize_review(raw: dict, *, shot_count: int) -> list[ReviewIssue]:
    """把 LLM 的审核输出规范成问题清单：分级白名单、丢弃空问题、索引越界归 None。"""
    issues: list[ReviewIssue] = []
    for item in raw.get("issues") or []:
        if not isinstance(item, dict):
            continue
        message = " ".join(str(item.get("message") or "").split())
        if not message:
            continue
        level = str(item.get("level") or "").strip().lower()
        if level not in LEVELS:
            level = "warning"
        index = item.get("shot_index")
        if not isinstance(index, int) or index < 0 or index >= shot_count:
            index = None
        issues.append(
            ReviewIssue(
                level=level,
                code=str(item.get("code") or "content").strip()[:40] or "content",
                message=message[:MAX_MESSAGE],
                shot_index=index,
                quote=_clean(item.get("quote"), MAX_QUOTE),
                suggestion=_clean(item.get("suggestion"), MAX_SUGGESTION),
            )
        )
    return issues


def _clean(value, limit: int) -> str | None:
    text = " ".join(str(value or "").split())
    return text[:limit] or None


def has_errors(issues: list[ReviewIssue]) -> bool:
    """是否存在 error 级问题（生成分镜的门禁条件）。"""
    return any(issue.level == "error" for issue in issues)


def counts(issues: list[ReviewIssue]) -> dict[str, int]:
    """按级计数（前端分级呈现与测试断言用）。"""
    return {
        "errors": sum(1 for issue in issues if issue.level == "error"),
        "warnings": sum(1 for issue in issues if issue.level == "warning"),
        "suggestions": sum(1 for issue in issues if issue.level == "suggestion"),
    }
