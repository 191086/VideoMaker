"""AI 内容导演：策划 → 脚本 → 分镜 Scene DSL，以及自然语言修改场景。

LLM 只产出受 Schema 约束的 JSON；校验失败时把具体字段错误回传给 LLM 修复，
重试次数有上限，超限则保留上一个可用版本（PRD §9.4）。
"""

from __future__ import annotations

import logging
import math
import re
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import get_args

from app.core.brief import normalize_brief, source_excerpt
from app.core.config import get_settings
from app.core.narrative import narrative_payload, resolve_pattern
from app.core.plan import PLAN_SECTION_LABELS, PLAN_SECTIONS, normalize_plan
from app.core.review import ReviewIssue, normalize_review
from app.core.templates import template_payload
from app.core.tokens import design_tokens
from app.schemas.scene import SceneIssue, TransitionType, validate_scene
from app.services import prompts
from app.services.catalog import frame_guide
from app.services.llm import LLMClient, LLMParseError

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


# ---------------------------------------------------------------------------
# 视觉自检回路
# ---------------------------------------------------------------------------

FrameRenderer = Callable[[dict], Awaitable[list["StillFrame"]]]


@dataclass
class StillFrame:
    """评审用静帧：时间（秒）与 PNG 字节。

    role 标记取帧意图：single 是常规采样点；pair_head / pair_tail 是一对紧密相邻的
    帧（间隔约 0.03 × 时长）——评审把它们放在一起对比运动的连续性（第三阶段升级）。
    """

    time: float
    png: bytes
    role: str = "single"


# 评审静帧的取帧位置（场景时长的比例）：中段看内容是否逐步呈现，末帧看完整构图。
# 末帧若正有元素处于淡出中途，渲染侧改取淡出开始前的一帧（projects._final_visible_frame）。
CRITIQUE_FRAME_RATIOS = (0.35, 0.7, 1.0)
# 相邻帧对的间隔（场景时长比例）：足够近才能对比「运动是否连续」，又足够远能看到位移。
CRITIQUE_PAIR_OFFSET = 0.03


@dataclass
class Critique:
    score: int
    verdict: str
    issues: list[dict] = field(default_factory=list)


@dataclass
class RefineRound:
    index: int
    """本轮开始时的评审分。"""
    score_before: int
    """本轮针对的问题；未做修改时为空。"""
    issues: list[dict] = field(default_factory=list)
    applied: bool = False
    note: str = ""


@dataclass
class RefineResult:
    scene: dict
    layout: dict | None
    changed: bool
    initial_score: int
    final_score: int
    verdict: str
    rounds: list[RefineRound] = field(default_factory=list)
    """最终版本仍存在的问题。"""
    remaining_issues: list[dict] = field(default_factory=list)


@dataclass
class _Candidate:
    """参与评分比较的一个场景版本。"""

    scene: dict
    layout: dict | None
    critique: Critique
    frames: list[StillFrame]


# steps[] 里一步的类型（走查 #3 Part B §3）：固定次序的 2R+1 步——初始评审 +
# 每轮修改、复评。这个字段名是前后端契约（PR 后端二定死），前端按它判断阶段。
STEP_INITIAL_REVIEW = "initial_review"
STEP_REVISE = "revise"
STEP_RECHECK = "recheck"


@dataclass
class RefineEvent:
    """refine_scene 的进度事件（长任务用）：回调只更新内存进度，不落库不等待。

    kind：step_start（一步开始）、attempt（修改步校验重试）、step_end（一步结束，
    评审步带 score、修改步带 attempts）、adopted（本轮复评超过最佳版本、候选被采纳，
    candidate 是补写用的版本快照）。
    """

    kind: str
    step: int
    """steps[] 的索引（0 起）。"""
    step_kind: str
    round: int = 0
    """轮次（1 起）；初始评审为 0。"""
    status: str | None = None
    """step_end 的结局：ok / error。"""
    score: int | None = None
    """step_end（评审步）的得分。"""
    attempts: int = 0
    """attempt / step_end（修改步）的校验重试序号或使用次数。"""
    candidate: dict | None = None
    """adopted 的版本快照：scene / layout / initial_score / score / verdict / issues / rounds。"""


def _round_record(round_: RefineRound) -> dict:
    """一轮的版本轨迹形态（键名 round）：场景版本的 issues 记录用，与 RefineOut 无关。"""
    return {
        "round": round_.index,
        "score_before": round_.score_before,
        "applied": round_.applied,
        "note": round_.note,
        "issues": round_.issues,
    }


def _parse_critique(data: dict) -> Critique:
    """容错解析评审输出：分数钳制到 0~100，问题条目只保留结构完整的，major 排在前面。"""
    try:
        score = int(round(float(data.get("score"))))
    except (TypeError, ValueError) as error:
        raise LLMParseError("评审结果缺少有效的 score") from error
    issues: list[dict] = []
    for item in data.get("issues") or []:
        if not isinstance(item, dict) or not str(item.get("problem") or "").strip():
            continue
        severity = str(item.get("severity") or "minor").lower()
        issues.append(
            {
                "severity": severity if severity in ("major", "minor") else "minor",
                "category": str(item.get("category") or "composition"),
                "element_id": str(item["element_id"]) if item.get("element_id") else None,
                "problem": str(item["problem"]).strip(),
                "suggestion": str(item.get("suggestion") or "").strip(),
            }
        )
    issues.sort(key=lambda issue: issue["severity"] != "major")
    return Critique(
        score=max(0, min(100, score)),
        verdict=str(data.get("verdict") or "").strip(),
        issues=issues[:5],
    )


def _refine_instruction(critique: Critique) -> str:
    """把评审问题转成逐条可执行的修改指令。"""
    lines = ["视觉评审发现以下问题，请逐条修复："]
    for index, issue in enumerate(critique.issues, start=1):
        target = f'元素 "{issue["element_id"]}"' if issue["element_id"] else "画面"
        suggestion = f"。修改建议：{issue['suggestion']}" if issue["suggestion"] else ""
        lines.append(f"{index}. {target}：{issue['problem']}{suggestion}")
    return "\n".join(lines)


def scene_canvas(canvas: dict | None) -> dict:
    """场景的画布：尺寸取项目的输出比例（没给时是默认的竖屏），背景统一用令牌 background。"""
    width = int((canvas or {}).get("width") or 0)
    height = int((canvas or {}).get("height") or 0)
    if width <= 0 or height <= 0:
        default = design_tokens()["canvas"]
        width, height = default["width"], default["height"]
    return {"width": width, "height": height, "background": "background"}


def _animation_end(value: object) -> float:
    """动画 end 的容错换算。真实 LLM 会输出 "5s" / null / "nan" / "inf" 这类非法值，
    这里不抛——非法值原样留在场景里，由 validate_scene 报类型错走修复重试
    （PRD §9.4），而不是让整个生成流程带着一个绕过校验链的异常崩掉。
    非有限值（nan / inf）按 0 计：float("nan") 不抛异常，但会在 duration 换算的
    ceil / 乘法里炸出 ValueError / OverflowError。"""
    try:
        result = float(value)
    except (TypeError, ValueError):
        return 0.0
    return result if math.isfinite(result) else 0.0


# 时长换算的上限钳制：1e308 这类合法但荒谬的数值在 *10 时溢出成 inf，ceil(inf) 抛
# OverflowError。百万秒（约 11.6 天）远超任何视频时长，只做防炸兜底，不影响正常场景。
_MAX_ANIMATION_END = 1e6


def _normalize_scene(
    raw: dict,
    *,
    shot_id: str,
    shot_title: str,
    duration: float,
    style: dict | None = None,
    canvas: dict | None = None,
) -> dict:
    """强制场景的画布、时长与引用字段与分镜一致。画布取项目的输出比例（竖屏 / 横屏）。"""
    scene = dict(raw)
    if style is not None:
        scene["style"] = style
    scene["scene_id"] = shot_id
    scene["narration_ref"] = shot_id
    scene["title"] = str(scene.get("title") or shot_title)
    scene["canvas"] = scene_canvas(canvas)

    # animations 为 null / 非 list 时不在这里崩：换算按空处理，原值留给 validate_scene
    # 报 validation issue，走校验修复重试。
    animations = scene.get("animations")
    max_end = max(
        (
            _animation_end(a.get("end", 0))
            for a in (animations if isinstance(animations, list) else [])
            if isinstance(a, dict)
        ),
        default=0,
    )
    scene["duration"] = max(float(duration), math.ceil(min(max_end, _MAX_ANIMATION_END) * 10) / 10)
    return scene


def _direction(brief: dict | None, source: tuple[str, str] | None) -> dict:
    """交给提示词的「创作方向」：创作要求里的时长 / 重点 / 表达方式 / 比例，以及用户最初的输入。"""
    direction: dict = {}
    if brief:
        direction["brief"] = {
            key: brief.get(key)
            for key in ("target_duration", "focus_points", "tone", "aspect_ratio")
        }
    if source:
        kind, content = source
        excerpt = source_excerpt(kind, content)
        if excerpt:
            direction["source"] = {"kind": kind, "content": excerpt}
    return direction


def normalize_shots(data: dict) -> list[dict]:
    """LLM 返回的 shots → 规范化的脚本字段（生成脚本与导入已有脚本共用）。"""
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
        transition = item.get("transition")
        normalized.append(
            {
                "title": str(item.get("title") or "未命名分镜")[:120],
                "narration": str(item.get("narration") or ""),
                "visual": str(item.get("visual") or ""),
                "duration": min(120.0, max(1.0, duration)),
                "components": [
                    str(c) for c in (item.get("components") or []) if isinstance(c, str)
                ],
                # 本镜头的核心知识点（一句话）与入场转场；转场不合法时按「无转场」处理。
                "key_message": " ".join(str(item.get("key_message") or "").split())[:300] or None,
                "transition": transition if transition in get_args(TransitionType) else "none",
            }
        )
    if not normalized:
        raise ValueError("LLM 返回的 shots 均无效")
    return normalized


class Director:
    def __init__(self, llm: LLMClient) -> None:
        self.llm = llm
        self.settings = get_settings()

    @property
    def provider(self) -> str:
        return self.llm.provider

    async def plan(
        self,
        *,
        topic: str,
        audience: str | None,
        target_duration: int | None = None,
        brief: dict | None = None,
        source: tuple[str, str] | None = None,
        template: dict | None = None,
        narrative_pattern: str | None = None,
    ) -> dict:
        """生成策划。内容模板（PRD §6）定 outline 结构，叙事节拍（第三阶段）定揭示顺序。"""
        payload = {
            "topic": topic,
            "audience": audience or "通用技术受众",
            "target_duration": target_duration,
            "template": template_payload(template),
            **_direction(brief, source),
        }
        pattern = resolve_pattern(narrative_pattern)
        if pattern:
            payload["narrative"] = narrative_payload(pattern)
        raw = await self.llm.complete_json(task="plan", system=prompts.PLAN_SYSTEM, payload=payload)
        # 用户指定了目标时长就以它为准；没指定时由模型按主题判断，缺省 60 秒。
        plan = normalize_plan(raw, target_duration=target_duration)
        if not plan["title"]:
            plan["title"] = topic
        return plan

    async def plan_section(
        self,
        section: str,
        *,
        topic: str,
        audience: str | None,
        plan: dict,
        template: dict | None = None,
        narrative_pattern: str | None = None,
    ) -> dict:
        """只重新生成策划里的指定部分，其余部分原样保留。

        PRD §5.2.2：用户可以要求 AI 重新生成策划的指定部分。
        """
        if section not in PLAN_SECTIONS:
            raise ValueError(f"未知的策划部分：{section}")
        payload = {
            "topic": topic,
            "audience": audience or "通用技术受众",
            "target_duration": plan.get("target_duration"),
            "plan": plan,
            "section": section,
            "template": template_payload(template),
        }
        pattern = resolve_pattern(narrative_pattern)
        if pattern:
            payload["narrative"] = narrative_payload(pattern)
        raw = await self.llm.complete_json(
            task="plan_section",
            system=prompts.PLAN_SECTION_SYSTEM,
            payload=payload,
            temperature=0.8,
        )
        if section not in raw:
            raise LLMParseError(f"LLM 未返回策划的「{PLAN_SECTION_LABELS[section]}」部分")
        return normalize_plan({**plan, section: raw[section]})

    async def script(
        self,
        *,
        topic: str,
        plan: dict,
        target_duration: int,
        brief: dict | None = None,
        source: tuple[str, str] | None = None,
        narrative_pattern: str | None = None,
    ) -> list[dict]:
        payload = {
            "topic": topic,
            "plan": plan,
            "target_duration": target_duration,
            **_direction(brief, source),
        }
        pattern = resolve_pattern(narrative_pattern)
        if pattern:
            payload["narrative"] = narrative_payload(pattern)
        data = await self.llm.complete_json(
            task="script", system=prompts.SCRIPT_SYSTEM, payload=payload
        )
        return normalize_shots(data)

    async def extract_brief(
        self, *, kind: str, content: str, explicit: dict | None = None
    ) -> tuple[dict, dict, str]:
        """从用户输入里提取创作要求，返回 (要求, 各字段来源, 建议的项目名)。

        explicit 是用户已经填好的字段：以用户为准，AI 的推断不覆盖它们。
        """
        payload = {"kind": kind, "content": source_excerpt(kind, content)}
        if explicit:
            payload["explicit"] = explicit
        raw = await self.llm.complete_json(
            task="brief", system=prompts.BRIEF_SYSTEM, payload=payload, temperature=0.2
        )
        brief, origins = normalize_brief(raw, explicit=explicit)
        name = " ".join(str(raw.get("name") or "").split())[:120]
        # 用户已经填了主题时，模型起的名字可能说的是它自己提取的另一个主题：
        # 名字里没有用户的主题，就退回用主题当名字。
        if not name or (origins["topic"] == "explicit" and brief["topic"] not in name):
            name = brief["topic"]
        return brief, origins, name

    async def publish_copy(self, *, topic: str, plan: dict, narrations: list[str]) -> dict:
        """生成发布文案（PRD §5.8.5）：平台标题、正文与话题标签建议。"""
        payload = {
            "topic": topic,
            "plan": plan,
            "narrations": [text[:400] for text in narrations if text.strip()][:12],
        }
        raw = await self.llm.complete_json(
            task="publish_copy", system=prompts.PUBLISH_COPY_SYSTEM, payload=payload
        )
        title = " ".join(str(raw.get("title") or "").split())[:40]
        description = str(raw.get("description") or "").strip()[:300]
        hashtags = [str(tag).lstrip("#").strip()[:20] for tag in raw.get("hashtags") or []]
        hashtags = [tag for tag in hashtags if tag][:6]
        if not title:
            raise LLMParseError("发布文案缺少有效的 title")
        return {"title": title, "description": description, "hashtags": hashtags}

    async def generate_component(self, *, instruction: str, existing: list[str]) -> dict:
        """按自然语言描述生成新动画组件的登记代码（PRD 第四阶段）。

        existing 是现有的元素类型清单：生成的 key 不能与它们重复。产出的代码文本由
        services.harvest 应用到仓库（scaffold 锚点插入 + 文件写入），应用后走门禁。
        """
        payload = {"instruction": instruction[:2000], "existing": existing[:20]}
        raw = await self.llm.complete_json(
            task="generate_component",
            system=prompts.COMPONENT_SYSTEM,
            payload=payload,
            temperature=0.3,
        )
        key = str(raw.get("key") or "").strip()
        if not re.fullmatch(r"[a-z][a-z0-9_]{1,40}", key):
            raise LLMParseError(f"生成的组件 key 不合法：{key!r}")
        for required in (
            "label",
            "desc",
            "props_ts",
            "python_props",
            "component_tsx",
            "catalog_props",
        ):
            if not str(raw.get(required) or "").strip():
                raise LLMParseError(f"生成的组件缺少 {required}")
        return {
            "key": key,
            "label": str(raw["label"]).strip()[:40],
            "desc": str(raw["desc"]).strip()[:300],
            "props_ts": str(raw["props_ts"]),
            "python_props": str(raw["python_props"]),
            "component_tsx": str(raw["component_tsx"]),
            "catalog_props": str(raw["catalog_props"])[:600],
        }

    async def review_script(self, *, topic: str, shots: list[dict]) -> list[ReviewIssue]:
        """技术内容审核（PRD §5.2.5）：检查脚本，输出 error / warning / suggestion 分级问题。

        shots 是 [{index, title, narration, visual, key_message}]；生成分镜场景之前调用，
        error 级问题由服务层阻止生成（用户确认忽略后放行）。
        """
        payload = {
            "topic": topic,
            "shots": [
                {
                    "index": shot.get("index"),
                    "title": str(shot.get("title") or "")[:60],
                    "narration": str(shot.get("narration") or "")[:400],
                    "visual": str(shot.get("visual") or "")[:300],
                    "key_message": str(shot.get("key_message") or "")[:200],
                }
                for shot in shots
            ][:12],
        }
        raw = await self.llm.complete_json(
            task="review", system=prompts.REVIEW_SYSTEM, payload=payload, temperature=0.2
        )
        return normalize_review(raw, shot_count=len(payload["shots"]))

    async def import_script(self, content: str, *, topic: str, target_duration: int) -> list[dict]:
        """把用户已有的视频脚本整理成结构化分镜：忠于原文，只做切分与补全画面建议。"""
        payload = {
            "topic": topic,
            "target_duration": target_duration,
            "script": source_excerpt("script", content),
        }
        data = await self.llm.complete_json(
            task="script_import",
            system=prompts.SCRIPT_IMPORT_SYSTEM,
            payload=payload,
            temperature=0.2,
        )
        return normalize_shots(data)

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
        key_message: str | None = None,
        components: list[str] | None = None,
        style: dict | None = None,
        canvas: dict | None = None,
        template_hint: dict | None = None,
        on_attempt: Callable[[int], None] | None = None,
    ) -> SceneGenResult:
        """生成分镜场景。canvas 是项目的画布（输出比例），决定安全区、分区与布局原型的几何。

        template_hint 是组合优先检索命中的场景模板说明（PRD §5.4）：存在时导演优先按
        模板骨架（layout 原型 + 动画清单）组织画面，参数按本镜头内容替换。
        on_attempt 在每次校验未通过、即将重试时被调用（参数是刚失败的尝试序号），
        长任务用它更新进度；重试逻辑与上限不变。
        """
        shot = {
            "id": shot_id,
            "title": shot_title,
            "narration": narration,
            "visual": visual,
            "duration": duration,
        }
        if key_message:
            # 脚本里这个镜头的核心知识点：画面上的文字与公式围绕它组织。
            shot["key_message"] = key_message
        payload: dict = {
            "shot": shot,
            "shot_id": shot_id,
            "shot_duration": duration,
            "components_hint": components or [],
            "index": index,
            "total": total,
            "topic": topic,
            "canvas": scene_canvas(canvas),
            "frame_guide": frame_guide(canvas),
        }
        if template_hint:
            payload["template_hint"] = template_hint
        return await self._generate_with_repair(
            task="scene",
            system=prompts.SCENE_SYSTEM,
            payload=payload,
            shot=shot,
            style=style,
            canvas=canvas,
            on_attempt=on_attempt,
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
        images: Sequence[bytes] | None = None,
        system: str = prompts.EDIT_SYSTEM,
        on_attempt: Callable[[int], None] | None = None,
    ) -> SceneGenResult:
        # 修改不改画幅：画布沿用场景自己的，安全区与分区说明按它生成。
        canvas = scene.get("canvas") or None
        shot = {"id": shot_id, "title": shot_title, "duration": duration}
        payload = {
            "scene": scene,
            "instruction": instruction,
            "shot_id": shot_id,
            "shot_duration": duration,
            "locked_elements": locked_elements or [],
            "frame_guide": frame_guide(canvas),
        }
        return await self._generate_with_repair(
            task="edit",
            system=system,
            payload=payload,
            shot=shot,
            style=scene.get("style"),
            images=images,
            canvas=canvas,
            on_attempt=on_attempt,
        )

    async def critique_scene(
        self,
        *,
        scene: dict,
        shot_id: str,
        shot_title: str,
        narration: str,
        visual: str,
        duration: float,
        frames: list[StillFrame],
    ) -> Critique:
        """把渲染静帧与 Scene DSL 一起交给多模态模型，按评审清单打分并列出问题。"""
        payload = {
            "shot": {
                "id": shot_id,
                "title": shot_title,
                "narration": narration,
                "visual": visual,
                "duration": duration,
            },
            "scene": scene,
            "frames": [
                {"index": i, "time": round(frame.time, 2), "role": frame.role}
                for i, frame in enumerate(frames)
            ],
            "frame_guide": frame_guide(scene.get("canvas") or None),
        }
        data = await self.llm.complete_json(
            task="critique",
            system=prompts.CRITIQUE_SYSTEM,
            payload=payload,
            temperature=0.2,
            images=[frame.png for frame in frames],
        )
        return _parse_critique(data)

    async def refine_scene(
        self,
        *,
        scene: dict,
        shot_id: str,
        shot_title: str,
        narration: str,
        visual: str,
        duration: float,
        locked_elements: list[str] | None = None,
        render_frames: FrameRenderer,
        accept: Callable[[dict], dict] | None = None,
        max_rounds: int | None = None,
        on_event: Callable[[RefineEvent], None] | None = None,
    ) -> RefineResult:
        """视觉自检回路：评审 → 按问题修改 → 复评，最多 max_rounds 轮，达标即停。

        render_frames 把场景渲染成评审用静帧；accept 在复评前对候选场景施加约束（如回填锁定元素），
        抛出 ValueError 表示拒绝该候选。只保留评分最高的版本，评分没有提高时保留原场景；
        某轮复评没有超过最佳版本时，下一轮从最佳版本而不是该轮候选继续修改。
        on_event 在每步开始、结束、校验重试与采纳时被同步调用（长任务据此上报进度；
        回调只更新内存，不落库不等待——落库由调用方的调度循环做）。
        """
        review_kwargs = {
            "shot_id": shot_id,
            "shot_title": shot_title,
            "narration": narration,
            "visual": visual,
            "duration": duration,
        }

        def emit(kind: str, step: int, step_kind: str, round_: int = 0, **kwargs) -> None:
            if on_event is not None:
                on_event(
                    RefineEvent(kind=kind, step=step, step_kind=step_kind, round=round_, **kwargs)
                )

        emit("step_start", 0, STEP_INITIAL_REVIEW)
        frames = await render_frames(scene)
        initial = best = current = _Candidate(
            scene,
            None,
            await self.critique_scene(scene=scene, frames=frames, **review_kwargs),
            frames,
        )
        emit("step_end", 0, STEP_INITIAL_REVIEW, status="ok", score=initial.critique.score)
        rounds: list[RefineRound] = []
        rounds_limit = max(1, max_rounds or self.settings.refine_max_rounds)

        for index in range(1, rounds_limit + 1):
            critique = current.critique
            if critique.score >= self.settings.refine_score_threshold:
                rounds.append(RefineRound(index, critique.score, note="画面已达标，无需修改"))
                break
            if not critique.issues:
                rounds.append(
                    RefineRound(
                        index,
                        critique.score,
                        note="评分偏低，但评审没有给出可执行的问题，保留原画面",
                    )
                )
                break

            emit("step_start", 2 * index - 1, STEP_REVISE, index)
            edited = await self.edit_scene(
                scene=current.scene,
                instruction=_refine_instruction(critique),
                shot_id=shot_id,
                shot_title=shot_title,
                duration=duration,
                locked_elements=locked_elements,
                images=[frame.png for frame in current.frames],
                system=prompts.REFINE_EDIT_SYSTEM,
                on_attempt=(
                    lambda attempt, step=2 * index - 1, round_=index: emit(
                        "attempt", step, STEP_REVISE, round_, attempts=attempt
                    )
                )
                if on_event is not None
                else None,
            )
            if not edited.success:
                logger.warning(
                    "视觉自检：第 %d 轮修改未通过校验：%s",
                    index,
                    [issue.message for issue in edited.issues][:3],
                )
                emit(
                    "step_end",
                    2 * index - 1,
                    STEP_REVISE,
                    index,
                    status="error",
                    attempts=edited.attempts,
                )
                rounds.append(
                    RefineRound(
                        index,
                        critique.score,
                        critique.issues,
                        note="AI 修改未通过 Schema 校验，保留原画面",
                    )
                )
                break

            rejected: str | None = None
            if accept is not None:
                try:
                    edited.scene = accept(edited.scene)
                except ValueError as error:
                    rejected = str(error)
            if rejected is not None:
                logger.warning("视觉自检：第 %d 轮候选被拒绝：%s", index, rejected)
                emit(
                    "step_end",
                    2 * index - 1,
                    STEP_REVISE,
                    index,
                    status="error",
                    attempts=edited.attempts,
                )
                rounds.append(
                    RefineRound(
                        index,
                        critique.score,
                        critique.issues,
                        note=f"AI 修改未被接受：{rejected}；保留原画面",
                    )
                )
                break
            emit(
                "step_end", 2 * index - 1, STEP_REVISE, index, status="ok", attempts=edited.attempts
            )

            emit("step_start", 2 * index, STEP_RECHECK, index)
            frames = await render_frames(edited.scene)
            recritique = await self.critique_scene(
                scene=edited.scene, frames=frames, **review_kwargs
            )
            emit("step_end", 2 * index, STEP_RECHECK, index, status="ok", score=recritique.score)
            current = _Candidate(edited.scene, edited.layout, recritique, frames)
            note = f"已针对 {len(critique.issues)} 个问题修改，复评 {recritique.score} 分"
            improved = recritique.score > best.critique.score
            if improved:
                best = current
            else:
                # 没有超过最佳版本：本轮结果不保留，下一轮从最佳版本继续，
                # 而不是在更差的候选上接着改。
                current = best
                note += f"，未超过此前的 {best.critique.score} 分，本轮修改不保留"
            rounds.append(
                RefineRound(index, critique.score, critique.issues, applied=True, note=note)
            )
            if improved and on_event is not None:
                # 采纳即快照：调用方存住内存，取消 / 失败时把最后采纳的版本补写一次。
                emit(
                    "adopted",
                    2 * index,
                    STEP_RECHECK,
                    index,
                    candidate={
                        "scene": best.scene,
                        "layout": best.layout,
                        "initial_score": initial.critique.score,
                        "score": best.critique.score,
                        "verdict": best.critique.verdict,
                        "issues": best.critique.issues,
                        # RefineRound 对象原样进快照：版本轨迹（round 键）与
                        # RefineOut（index 键）各按自己的形态序列化。
                        "rounds": list(rounds),
                    },
                )

        return RefineResult(
            scene=best.scene,
            layout=best.layout,
            changed=best is not initial,
            initial_score=initial.critique.score,
            final_score=best.critique.score,
            verdict=best.critique.verdict,
            rounds=rounds,
            remaining_issues=best.critique.issues,
        )

    async def _generate_with_repair(
        self,
        *,
        task: str,
        system: str,
        payload: dict,
        shot: dict,
        style: dict | None = None,
        images: Sequence[bytes] | None = None,
        canvas: dict | None = None,
        on_attempt: Callable[[int], None] | None = None,
    ) -> SceneGenResult:
        max_attempts = max(1, self.settings.llm_max_repair_attempts)
        last_issues: list[SceneIssue] = []
        for attempt in range(1, max_attempts + 1):
            raw = await self.llm.complete_json(
                task=task, system=system, payload=payload, images=images
            )
            candidate = _normalize_scene(
                raw,
                shot_id=shot["id"],
                shot_title=shot["title"],
                duration=shot["duration"],
                style=style,
                canvas=canvas,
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
            if on_attempt is not None and attempt < max_attempts:
                # 还有下一次重试才回调：最后一次校验失败没有「第 3/3 次重试」可显示。
                on_attempt(attempt)
            payload = {
                **payload,
                "previous_output": raw,
                "validation_errors": validation.issue_lines(),
                "repair_note": "上一版输出未通过 Schema 校验，请修正错误后输出完整 Scene JSON。",
            }
        return SceneGenResult(scene=None, attempts=max_attempts, issues=last_issues)
