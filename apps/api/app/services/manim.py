"""Manim 数学动画片段：内置模板库、隔离渲染与缓存。

PRD §9.3：Manim 产物作为视频素材嵌入场景，不在渲染阶段维护第二套动画实现。
这里只执行仓库内经过验证的参数化模板（apps/api/manim_templates/）——LLM 与用户都只填参数，
不能提交任意 Manim 代码（PRD §3.2 非目标：开放式执行任意代码）。

片段按内容哈希缓存到对象存储：同一模板、同一参数、同一时长与配色只渲染一次，
所以参数没变的场景在保存 / 重新生成时不会重复渲染，缓存的 key 本身就是「是否需要重渲染」的判据。
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import shutil
import signal
import subprocess
import tempfile
import threading
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.core.config import get_settings
from app.core.media import MEDIA_SCHEME
from app.core.tokens import design_tokens, resolve_tokens
from app.services.storage import get_storage

# 渲染命令行、输出规格或模板运行约定（环境变量、参数含义）变化时提升，让旧缓存失效。
MANIM_PIPELINE_VERSION = "1"
MANIM_FPS = 30
# 模板消费的令牌子集：背景与强调色随项目配色走，片段与全片风格一致。
_COLOR_KEYS = ("background", "accent", "warm", "blue", "muted", "grid", "text", "soft", "danger")
_QUALITIES = {"low": ("-ql", 480), "medium": ("-qm", 720), "high": ("-qh", 1080)}
_RENDER_SLOTS = threading.Semaphore(2)


class ManimError(Exception):
    """Manim 片段渲染失败（模板 / 参数无效、渲染出错或超时）。"""


# ---------------------------------------------------------------------------
# 模板库
# ---------------------------------------------------------------------------


class GradientDescentParams(BaseModel):
    """梯度下降：参数点沿一维损失曲线迭代到谷底。"""

    learning_rate: float = Field(0.12, gt=0, le=1, description="学习率 η")
    steps: int = Field(8, ge=2, le=20, description="迭代步数")
    start_x: float = Field(-2.8, ge=-3.5, le=3.5, description="初始参数 θ₀")


class GaussianParams(BaseModel):
    """高斯分布：标准正态曲线平移到均值 μ，再伸缩到标准差 σ。"""

    mu: float = Field(0.0, ge=-2, le=2, description="均值 μ")
    sigma: float = Field(1.0, ge=0.3, le=2, description="标准差 σ")
    show_area: bool = Field(True, description="是否标出 μ±σ 区间（约 68%）")


class MatrixTransformParams(BaseModel):
    """矩阵变换：2×2 矩阵作用于整个平面。"""

    matrix: list[float] = Field(
        default_factory=lambda: [1.5, 0.5, 0.5, 1.0],
        min_length=4,
        max_length=4,
        description="2×2 矩阵，行主序 [a, b, c, d]：x' = a·x + b·y，y' = c·x + d·y",
    )

    @field_validator("matrix")
    @classmethod
    def _check_matrix(cls, value: list[float]) -> list[float]:
        if any(abs(v) > 3 for v in value):
            raise ValueError("矩阵元素必须在 -3 ~ 3 之间")
        a, b, c, d = value
        if abs(a * d - b * c) < 0.1:
            raise ValueError("矩阵必须可逆：行列式 ad − bc 的绝对值不能小于 0.1")
        return value


@dataclass(frozen=True)
class ManimTemplate:
    name: str
    description: str
    params: type[BaseModel]
    default_duration: float
    min_duration: float
    max_duration: float


TEMPLATES: dict[str, ManimTemplate] = {
    "gradient_descent": ManimTemplate(
        name="gradient_descent",
        description="梯度下降：参数点沿一维损失曲线迭代到谷底，每步展示参数值与梯度方向。",
        params=GradientDescentParams,
        default_duration=8.0,
        min_duration=3.0,
        max_duration=30.0,
    ),
    "gaussian": ManimTemplate(
        name="gaussian",
        description="高斯分布：标准正态曲线先平移到均值 μ，再伸缩到标准差 σ，阴影标出 μ±σ 区间。",
        params=GaussianParams,
        default_duration=8.0,
        min_duration=3.0,
        max_duration=30.0,
    ),
    "matrix_transform": ManimTemplate(
        name="matrix_transform",
        description="矩阵变换：2×2 矩阵作用于整个平面，网格、单位正方形与基向量连续变形。",
        params=MatrixTransformParams,
        default_duration=8.0,
        min_duration=3.0,
        max_duration=30.0,
    ),
}


def _bounds(info: Any) -> dict[str, Any]:
    """从字段的约束里取出取值范围，给 LLM 与界面看的精简说明（键名沿用 JSON Schema）。"""
    bounds: dict[str, Any] = {}
    for constraint in info.metadata:
        for attr, key in (
            ("ge", "minimum"),
            ("gt", "exclusiveMinimum"),
            ("le", "maximum"),
            ("lt", "exclusiveMaximum"),
        ):
            value = getattr(constraint, attr, None)
            if value is not None:
                bounds.setdefault(key, value)
    return bounds


def template_catalog() -> list[dict[str, Any]]:
    """模板清单：名称、用途、参数（类型 / 默认值 / 范围 / 说明）。供 API 与 LLM 目录共用。"""
    catalog: list[dict[str, Any]] = []
    for spec in TEMPLATES.values():
        fields = spec.params.model_fields
        params: dict[str, dict[str, Any]] = {}
        for name, info in fields.items():
            params[name] = {
                # 用 default_factory 的字段，info.default 是 PydanticUndefined，要取出实际默认值。
                "default": info.get_default(call_default_factory=True),
                "description": info.description or "",
                **_bounds(info),
            }
        catalog.append(
            {
                "name": spec.name,
                "description": spec.description,
                "params": params,
                "default_duration": spec.default_duration,
                "min_duration": spec.min_duration,
                "max_duration": spec.max_duration,
            }
        )
    return catalog


# ---------------------------------------------------------------------------
# 渲染
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ManimClip:
    key: str
    """场景里使用的媒体引用：media://<对象 key>。"""
    src: str
    duration: float
    width: int
    height: int


def _api_dir() -> Path:
    return get_settings().repo_root / "apps" / "api"


def _template_dir() -> Path:
    return _api_dir() / "manim_templates"


def _quality() -> tuple[str, int]:
    quality = get_settings().manim_quality
    if quality not in _QUALITIES:
        raise ManimError(f"不支持的 Manim 渲染质量：{quality}，可选 {', '.join(_QUALITIES)}")
    return _QUALITIES[quality]


def _colors(style: dict[str, Any] | None) -> dict[str, str]:
    tokens = resolve_tokens(style)
    raw = design_tokens()["color"]
    return {key: tokens["color"].get(key, raw[key]["value"]) for key in _COLOR_KEYS}


def _normalize_duration(name: str, duration: float | None) -> float:
    spec = TEMPLATES[name]
    requested = spec.default_duration if duration is None else float(duration)
    return min(spec.max_duration, max(spec.min_duration, requested))


def clip_key(
    name: str, params: dict[str, Any], duration: float | None, style: dict[str, Any] | None
) -> str:
    """片段的对象 key：由模板源码、参数、时长、质量与配色共同决定，内容相同即命中缓存。"""
    if name not in TEMPLATES:
        raise ManimError(f"未知的 Manim 模板：{name}，可用模板：{', '.join(TEMPLATES)}")
    try:
        normalized = TEMPLATES[name].params.model_validate(params or {}).model_dump()
    except ValueError as error:
        raise ManimError(f"Manim 模板 {name} 的参数无效：{error}") from error
    seconds = _normalize_duration(name, duration)
    source = (_template_dir() / f"{name}.py").read_bytes()
    digest = hashlib.sha256(
        json.dumps(
            {
                "template": name,
                "source": hashlib.sha256(source).hexdigest(),
                "params": normalized,
                "duration": round(seconds, 3),
                "colors": _colors(style),
                "quality": _quality()[1],
                "pipeline": MANIM_PIPELINE_VERSION,
            },
            sort_keys=True,
            ensure_ascii=False,
        ).encode()
    ).hexdigest()[:16]
    return f"manim/{name}/{digest}.mp4"


def _limit_resources(cpu_seconds: int) -> None:
    """在子进程里限制 CPU 时间与地址空间；平台不支持的限制静默跳过。"""
    import resource

    try:
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds))
    except (ValueError, OSError):
        pass
    try:
        gigabytes = 6 * 1024**3
        resource.setrlimit(resource.RLIMIT_AS, (gigabytes, gigabytes))
    except (ValueError, OSError):
        pass


def render_clip(
    name: str, params: dict[str, Any], duration: float | None, style: dict[str, Any] | None
) -> ManimClip:
    """渲染（或从缓存取）一个 Manim 片段。同步阻塞，调用方放到线程里跑。"""
    settings = get_settings()
    key = clip_key(name, params, duration, style)
    quality_flag, height = _quality()
    width = height * 16 // 9
    seconds = _normalize_duration(name, duration)
    storage = get_storage()
    if storage.exists(key):
        return ManimClip(
            key=key, src=MEDIA_SCHEME + key, duration=seconds, width=width, height=height
        )

    normalized = TEMPLATES[name].params.model_validate(params or {}).model_dump()
    env = {
        **os.environ,
        "VM_PARAMS": json.dumps({**normalized, "duration": seconds}, ensure_ascii=False),
        "VM_COLORS": json.dumps(_colors(style), ensure_ascii=False),
        "MPLBACKEND": "Agg",
    }
    uv_bin = shutil.which(settings.uv_bin) or settings.uv_bin
    with tempfile.TemporaryDirectory(prefix="videomaker-manim-") as media_dir:
        command = [
            uv_bin,
            "run",
            "manim",
            "render",
            quality_flag,
            "--fps",
            str(MANIM_FPS),
            "--media_dir",
            media_dir,
            "--disable_caching",
            "--format",
            "mp4",
            str(_template_dir() / f"{name}.py"),
            "Template",
        ]
        with _RENDER_SLOTS:
            # 独立进程组：超时后整组终止，不会留下孤儿 manim 进程。
            process = subprocess.Popen(
                command,
                cwd=_api_dir(),
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                start_new_session=True,
                preexec_fn=partial(_limit_resources, settings.manim_timeout + 10),
            )
            try:
                _, stderr = process.communicate(timeout=settings.manim_timeout)
            except subprocess.TimeoutExpired as error:
                os.killpg(process.pid, signal.SIGKILL)
                process.communicate()
                raise ManimError(
                    f"Manim 模板 {name} 渲染超时（{settings.manim_timeout}s）"
                ) from error
        output = Path(media_dir) / "videos" / name / f"{height}p{MANIM_FPS}" / "Template.mp4"
        if process.returncode != 0 or not output.exists():
            tail = (stderr or "")[-1200:]
            raise ManimError(f"Manim 模板 {name} 渲染失败：\n{tail}")
        storage.put_file(key, output, content_type="video/mp4")
    return ManimClip(key=key, src=MEDIA_SCHEME + key, duration=seconds, width=width, height=height)


async def ensure_clip(
    name: str, params: dict[str, Any], duration: float | None, style: dict[str, Any] | None
) -> ManimClip:
    return await asyncio.to_thread(render_clip, name, params, duration, style)


async def prepare_scene_media(scene: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """渲染场景里带 `manim` 的 video 元素并回填 src，返回 (新场景, 失败条目列表)。

    失败条目与 dsl_errors 同一结构（{path, message}）。

    元素当前 src 等于按参数算出的 key 时直接跳过（缓存命中），所以保存与 AI 修改不会重复渲染。
    渲染失败的元素保持原样（没有 src 时画占位面板），错误说明交给调用方展示，不阻塞其它元素。
    """
    elements = [
        element if isinstance(element, dict) else {} for element in scene.get("elements") or []
    ]
    style = scene.get("style")
    targets: list[tuple[int, dict[str, Any], float]] = []
    for index, element in enumerate(elements):
        props = element.get("props") or {}
        spec = props.get("manim")
        if element.get("type") != "video" or not isinstance(spec, dict):
            continue
        # 片段要覆盖场景里从 startAt 起的整段时间。
        needed = float(scene.get("duration") or 0) + float(props.get("startAt") or 0)
        targets.append((index, spec, needed))

    if not targets:
        # 场景里没有要渲染的片段：原样返回，不产生新的对象。
        return scene, []

    results = await asyncio.gather(
        *(
            ensure_clip(str(spec.get("template")), spec.get("params") or {}, needed, style)
            for _, spec, needed in targets
        ),
        return_exceptions=True,
    )
    warnings: list[dict[str, str]] = []
    for (index, _spec, _needed), result in zip(targets, results, strict=True):
        element = elements[index]
        if isinstance(result, BaseException):
            if not isinstance(result, ManimError):
                raise result
            # 与 dsl_errors 的其它条目同一结构（{path, message}），工作台按同一种方式展示。
            warnings.append(
                {
                    "path": f"elements[{index}].props.manim",
                    "message": f'元素 "{element.get("id")}" 的 Manim 片段渲染失败：{result}',
                }
            )
            continue
        props = dict(element.get("props") or {})
        props["src"] = result.src
        elements[index] = {**element, "props": props}
    # SQLAlchemy 不跟踪 JSON 列的原地修改：整体返回新对象。
    return {**scene, "elements": elements}, warnings
