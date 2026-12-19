"""AI 内容导演：策划 → 脚本 → 分镜 Scene DSL，以及自然语言修改场景。

LLM 只产出受 Schema 约束的 JSON；校验失败时把具体字段错误回传给 LLM 修复，
重试次数有上限，超限则保留上一个可用版本（PRD §9.4）。
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field

from app.core.config import get_settings
from app.schemas.scene import CANVAS_HEIGHT, CANVAS_WIDTH, SceneIssue, validate_scene
from app.services import prompts
from app.services.llm import LLMClient

logger = logging.getLogger(__name__)


@dataclass
class SceneGenResult:
    scene: dict | None
    attempts: int
    issues: list[SceneIssue] = field(default_factory=list)
    """LLM 产出的原始 layout（archetype + slots）；用于语义化编辑与版本追溯。"""
    layout: dict | None = None

    @property
    def success(self) -> bool:
        return self.scene is not None


def _normalize_scene(
    raw: dict,
    *,
    shot_id: str,
    shot_title: str,
    duration: float,
    style: dict | None = None,
) -> dict:
    """强制场景的画布、时长与引用字段与分镜一致。"""
    scene = dict(raw)
    if style is not None:
        scene["style"] = style
    scene["scene_id"] = shot_id
    scene["narration_ref"] = shot_id
    scene["title"] = str(scene.get("title") or shot_title)
    canvas = dict(scene.get("canvas") or {})
    canvas["width"] = CANVAS_WIDTH
    canvas["height"] = CANVAS_HEIGHT
    canvas.setdefault("background", "#0E1116")
    scene["canvas"] = canvas

    max_end = max(
        (float(a.get("end", 0)) for a in scene.get("animations", []) if isinstance(a, dict)),
        default=0,
    )
    scene["duration"] = max(float(duration), math.ceil(max_end * 10) / 10)
    return scene


class Director:
    def __init__(self, llm: LLMClient) -> None:
        self.llm = llm
        self.settings = get_settings()

    @property
    def provider(self) -> str:
        return self.llm.provider

    async def plan(self, *, topic: str, audience: str | None, target_duration: int = 60) -> dict:
        payload = {
            "topic": topic,
            "audience": audience or "通用技术受众",
            "target_duration": target_duration,
        }
        plan = await self.llm.complete_json(
            task="plan", system=prompts.PLAN_SYSTEM, payload=payload
        )
        plan.setdefault("target_duration", target_duration)
        plan.setdefault("core_points", [])
        plan.setdefault("outline", [])
        if not plan.get("title"):
            plan["title"] = topic
        return plan

    async def script(self, *, topic: str, plan: dict, target_duration: int) -> list[dict]:
        payload = {"topic": topic, "plan": plan, "target_duration": target_duration}
        data = await self.llm.complete_json(
            task="script", system=prompts.SCRIPT_SYSTEM, payload=payload
        )
        shots = data.get("shots")
        if not isinstance(shots, list) or not shots:
            raise ValueError("LLM 未返回有效的 shots")
        normalized: list[dict] = []
        for item in shots:
            if not isinstance(item, dict):
                continue
            try:
                duration = float(item.get("duration") or 8)
            except (TypeError, ValueError):
                duration = 8.0
            normalized.append(
                {
                    "title": str(item.get("title") or "未命名分镜")[:120],
                    "narration": str(item.get("narration") or ""),
                    "visual": str(item.get("visual") or ""),
                    "duration": min(120.0, max(1.0, duration)),
                    "components": [
                        str(c) for c in (item.get("components") or []) if isinstance(c, str)
                    ],
                }
            )
        if not normalized:
            raise ValueError("LLM 返回的 shots 均无效")
        return normalized

    async def scene(
        self,
        *,
        shot_id: str,
        shot_title: str,
        narration: str,
        visual: str,
        duration: float,
        index: int,
        total: int,
        topic: str,
        components: list[str] | None = None,
        style: dict | None = None,
    ) -> SceneGenResult:
        shot = {
            "id": shot_id,
            "title": shot_title,
            "narration": narration,
            "visual": visual,
            "duration": duration,
        }
        payload: dict = {
            "shot": shot,
            "shot_id": shot_id,
            "shot_duration": duration,
            "components_hint": components or [],
            "index": index,
            "total": total,
            "topic": topic,
        }
        return await self._generate_with_repair(
            task="scene",
            system=prompts.SCENE_SYSTEM,
            payload=payload,
            shot=shot,
            style=style,
        )

    async def edit_scene(
        self,
        *,
        scene: dict,
        instruction: str,
        shot_id: str,
        shot_title: str,
        duration: float,
        locked_elements: list[str] | None = None,
    ) -> SceneGenResult:
        shot = {"id": shot_id, "title": shot_title, "duration": duration}
        payload = {
            "scene": scene,
            "instruction": instruction,
            "shot_id": shot_id,
            "shot_duration": duration,
            "locked_elements": locked_elements or [],
        }
        return await self._generate_with_repair(
            task="edit",
            system=prompts.EDIT_SYSTEM,
            payload=payload,
            shot=shot,
            style=scene.get("style"),
        )

    async def _generate_with_repair(
        self,
        *,
        task: str,
        system: str,
        payload: dict,
        shot: dict,
        style: dict | None = None,
    ) -> SceneGenResult:
        max_attempts = max(1, self.settings.llm_max_repair_attempts)
        last_issues: list[SceneIssue] = []
        for attempt in range(1, max_attempts + 1):
            raw = await self.llm.complete_json(task=task, system=system, payload=payload)
            candidate = _normalize_scene(
                raw,
                shot_id=shot["id"],
                shot_title=shot["title"],
                duration=shot["duration"],
                style=style,
            )
            validation = validate_scene(candidate, lint=True)
            if validation.success and validation.scene is not None:
                raw_layout = candidate.get("layout")
                return SceneGenResult(
                    scene=validation.scene,
                    attempts=attempt,
                    layout=raw_layout if isinstance(raw_layout, dict) else None,
                )
            last_issues = validation.issues
            logger.warning(
                "Scene 生成未通过校验（第 %d 次）：%s", attempt, validation.issue_lines()[:5]
            )
            payload = {
                **payload,
                "previous_output": raw,
                "validation_errors": validation.issue_lines(),
                "repair_note": "上一版输出未通过 Schema 校验，请修正错误后输出完整 Scene JSON。",
            }
        return SceneGenResult(scene=None, attempts=max_attempts, issues=last_issues)
