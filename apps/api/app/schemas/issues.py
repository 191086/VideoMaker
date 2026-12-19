"""Scene 校验错误结构。独立成模块，避免 schema 与布局服务互相导入。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class SceneIssue:
    """字段路径（例如 elements[0].props.width）与错误信息。"""

    path: str
    message: str

    def as_dict(self) -> dict[str, str]:
        return {"path": self.path, "message": self.message}
