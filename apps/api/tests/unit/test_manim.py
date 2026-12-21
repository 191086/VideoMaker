"""Manim 模板管线（纯逻辑）：模板目录、内容寻址的缓存 key、隔离渲染的编排、场景媒体准备。

conftest 已把渲染换成假实现；这里需要验证真实渲染编排（命令行、进程组、失败、超时）的用例
会把它换回原实现，并伪造子进程与对象存储——同样不运行 Manim、不触碰 MinIO。
HTTP 路由的测试在 tests/integration/test_manim_api.py。
"""

import json
import re
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

import app.services.manim as manim
from app.core.config import get_settings
from app.core.media import MEDIA_SCHEME

# 在 conftest 的 autouse 替换生效之前拿到原实现（模块导入发生在 fixture 之前）。
REAL_RENDER_CLIP = manim.render_clip


class _Storage:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.content_types: list[str] = []

    def exists(self, key: str) -> bool:
        return key in self.objects

    def put_file(self, key: str, path, content_type: str = "") -> str:
        self.objects[key] = Path(path).read_bytes()
        self.content_types.append(content_type)
        return key


@pytest.fixture
def render_env(monkeypatch):
    """真实的 render_clip + 伪造的子进程与对象存储。返回 (记录器, 存储)。"""
    record = SimpleNamespace(
        commands=[], envs=[], kwargs=None, killed=[], timeout=False, stderr="", returncode=0
    )
    storage = _Storage()
    settings = SimpleNamespace(
        repo_root=get_settings().repo_root, manim_quality="medium", manim_timeout=5, uv_bin="uv"
    )

    class FakeProcess:
        pid = 4242

        def __init__(self, command, **kwargs):
            self.command = command
            record.commands.append(command)
            record.envs.append(kwargs["env"])
            record.kwargs = kwargs
            self.returncode = record.returncode

        def communicate(self, timeout=None):
            if record.timeout:
                # 第一次等待超时；进程组被杀之后再等待则正常返回（进程已结束）。
                record.timeout = False
                raise subprocess.TimeoutExpired(self.command, timeout)
            # 模拟 manim 的产物布局：<media_dir>/videos/<模板名>/<高度>p30/Template.mp4。
            media_dir = Path(self.command[self.command.index("--media_dir") + 1])
            template = Path(next(arg for arg in self.command if arg.endswith(".py"))).stem
            output = media_dir / "videos" / template / "720p30" / "Template.mp4"
            output.parent.mkdir(parents=True)
            output.write_bytes(b"fake-mp4")
            return ("", record.stderr)

    monkeypatch.setattr(manim, "render_clip", REAL_RENDER_CLIP)
    monkeypatch.setattr(manim, "get_settings", lambda: settings)
    monkeypatch.setattr(manim, "get_storage", lambda: storage)
    monkeypatch.setattr(manim.subprocess, "Popen", FakeProcess)
    monkeypatch.setattr(manim.os, "killpg", lambda pid, sig: record.killed.append((pid, sig)))
    return record, storage


# ---------------------------------------------------------------------------
# 模板目录与缓存 key
# ---------------------------------------------------------------------------


def test_template_catalog_lists_every_template_with_param_bounds() -> None:
    catalog = {item["name"]: item for item in manim.template_catalog()}
    assert (
        set(catalog) == set(manim.TEMPLATES) == {"gradient_descent", "gaussian", "matrix_transform"}
    )
    rate = catalog["gradient_descent"]["params"]["learning_rate"]
    assert rate["default"] == 0.12
    # 取值范围用 JSON Schema 的键名：gt 是开区间，le 是闭区间。
    assert rate["exclusiveMinimum"] == 0
    assert rate["maximum"] == 1
    assert catalog["gradient_descent"]["min_duration"] == 3.0
    assert set(catalog["matrix_transform"]["params"]) == {"matrix"}
    # 用 default_factory 的字段也要给出可序列化的默认值（接口与 LLM 目录都读它）。
    assert catalog["matrix_transform"]["params"]["matrix"]["default"] == [1.5, 0.5, 0.5, 1.0]
    json.dumps(catalog)


def test_clip_key_is_deterministic_and_content_addressed() -> None:
    base = manim.clip_key("gradient_descent", {"steps": 8}, 8, None)
    assert base.startswith("manim/gradient_descent/")
    assert manim.clip_key("gradient_descent", {"steps": 8}, 8, None) == base
    # 省略的参数按默认值规范化：显式写出默认值得到同一个 key。
    explicit = {"steps": 8, "learning_rate": 0.12, "start_x": -2.8}
    assert manim.clip_key("gradient_descent", explicit, 8, None) == base
    # 参数、时长、配色任一变化都是另一段片段。
    assert manim.clip_key("gradient_descent", {"steps": 9}, 8, None) != base
    assert manim.clip_key("gradient_descent", {"steps": 8}, 10, None) != base
    violet = {"palette": "violet", "fontScale": 1, "motion": "normal"}
    assert manim.clip_key("gradient_descent", {"steps": 8}, 8, violet) != base
    # 时长被钳到模板允许的范围内：过短 / 过长的请求落在同一个 key 上。
    assert manim.clip_key("gaussian", {}, 0.5, None) == manim.clip_key("gaussian", {}, 3, None)
    assert manim.clip_key("gaussian", {}, 999, None) == manim.clip_key("gaussian", {}, 30, None)


def test_every_template_is_a_registered_latex_free_scene() -> None:
    """模板库的硬约束：每个模板文件对应一个已登记的模板、定义 Template 场景，并且不依赖 LaTeX。

    Manim 自带的刻度数字、MathTex、DecimalNumber 都要调用 latex 可执行文件，而 LaTeX 不在项目
    前置依赖里；模板只能用 Pango 的 Text 排版，否则在没有 LaTeX 的机器上渲染会直接失败。
    """
    template_dir = get_settings().repo_root / "apps" / "api" / "manim_templates"
    files = sorted(path.name for path in template_dir.glob("*.py"))
    assert files == sorted(f"{name}.py" for name in manim.TEMPLATES)
    latex_only = re.compile(r"\b(MathTex|Tex|DecimalNumber|Integer|SingleStringMathTex)\s*\(")
    for name in files:
        source = (template_dir / name).read_text(encoding="utf-8")
        assert "class Template(Scene):" in source, name
        assert 'os.environ.get("VM_PARAMS"' in source, name
        assert not latex_only.search(source), f"{name} 依赖 LaTeX"


def test_clip_key_rejects_unknown_template_and_invalid_params() -> None:
    with pytest.raises(manim.ManimError, match="未知"):
        manim.clip_key("not_a_template", {}, 8, None)
    with pytest.raises(manim.ManimError, match="参数无效"):
        manim.clip_key("gradient_descent", {"learning_rate": 5}, 8, None)
    with pytest.raises(manim.ManimError, match="可逆"):
        manim.clip_key("matrix_transform", {"matrix": [1, 1, 1, 1]}, 8, None)


# ---------------------------------------------------------------------------
# 渲染编排
# ---------------------------------------------------------------------------


def test_render_clip_returns_cached_clip_without_starting_a_process(render_env) -> None:
    record, storage = render_env
    key = manim.clip_key("gaussian", {"mu": 0.5}, 8, None)
    storage.objects[key] = b"cached"

    clip = manim.render_clip("gaussian", {"mu": 0.5}, 8, None)

    assert clip.key == key
    assert clip.src == MEDIA_SCHEME + key
    assert (clip.width, clip.height, clip.duration) == (1280, 720, 8)
    assert record.commands == []


def test_render_clip_runs_the_template_in_an_isolated_process_group(render_env) -> None:
    record, storage = render_env
    violet = {"palette": "violet", "fontScale": 1, "motion": "normal"}

    clip = manim.render_clip("gradient_descent", {"steps": 4, "learning_rate": 0.2}, 12, violet)

    command = record.commands[0]
    assert command[command.index("manim") + 1] == "render"
    assert "-qm" in command and command[command.index("--fps") + 1] == "30"
    assert "--disable_caching" in command and command[-1] == "Template"
    # 只能执行仓库内的模板文件：路径由模板名解析到模板目录，不是调用方给的任意路径。
    template = Path(next(arg for arg in command if arg.endswith(".py")))
    assert template.name == "gradient_descent.py" and template.is_file()
    assert (
        template.parent.resolve()
        == (get_settings().repo_root / "apps" / "api" / "manim_templates").resolve()
    )

    kwargs = record.kwargs
    # 独立进程组（超时可整组终止）、关闭标准输入、带资源限制、在 API 目录下执行。
    assert kwargs["start_new_session"] is True
    assert kwargs["stdin"] == subprocess.DEVNULL
    assert callable(kwargs["preexec_fn"])
    assert Path(kwargs["cwd"]).resolve() == (get_settings().repo_root / "apps" / "api").resolve()

    env = record.envs[0]
    params = json.loads(env["VM_PARAMS"])
    # 参数经 Schema 规范化（补默认值），并带上请求的时长。
    assert params == {"learning_rate": 0.2, "steps": 4, "start_x": -2.8, "duration": 12}
    # 颜色来自设计令牌，随项目配色走。
    colors = json.loads(env["VM_COLORS"])
    assert colors["accent"] == "#A78BFA" and colors["background"] == "#0E1116"

    # 产物上传对象存储，场景里用 media:// 引用。
    assert storage.objects[clip.key] == b"fake-mp4"
    assert storage.content_types == ["video/mp4"]
    assert clip.src == MEDIA_SCHEME + clip.key


def test_render_clip_reports_failure_with_the_log_tail(render_env) -> None:
    record, storage = render_env
    record.returncode = 1
    record.stderr = "NameError: something broke"

    with pytest.raises(manim.ManimError, match="something broke"):
        manim.render_clip("gaussian", {}, 8, None)
    assert storage.objects == {}


def test_render_clip_kills_the_process_group_on_timeout(render_env) -> None:
    record, storage = render_env
    record.timeout = True

    with pytest.raises(manim.ManimError, match="超时"):
        manim.render_clip("gaussian", {}, 8, None)

    # 整个进程组被终止，不会留下孤儿 manim 进程。
    assert record.killed == [(4242, manim.signal.SIGKILL)]
    assert storage.objects == {}


# ---------------------------------------------------------------------------
# 场景媒体准备
# ---------------------------------------------------------------------------


def _video(element_id: str, template: str, params: dict, **props) -> dict:
    return {
        "id": element_id,
        "type": "video",
        "props": {
            "x": 100,
            "y": 400,
            "width": 880,
            "height": 495,
            "manim": {"template": template, "params": params},
            **props,
        },
    }


async def test_prepare_scene_media_fills_src_and_covers_start_offset(monkeypatch) -> None:
    rendered: list[tuple[str, float | None]] = []

    async def fake_ensure(name, params, duration, style):
        rendered.append((name, duration))
        key = manim.clip_key(name, params, duration, style)
        return manim.ManimClip(
            key=key, src=MEDIA_SCHEME + key, duration=duration or 0, width=1280, height=720
        )

    monkeypatch.setattr(manim, "ensure_clip", fake_ensure)
    style = {"palette": "emerald", "fontScale": 1, "motion": "normal"}
    scene = {
        "duration": 10,
        "style": style,
        "elements": [
            {
                "id": "title",
                "type": "text",
                "props": {"x": 0, "y": 0, "width": 10, "height": 10, "text": "t"},
            },
            _video("a", "gradient_descent", {"steps": 6}),
            _video("b", "gaussian", {"mu": 1}, startAt=2),
        ],
    }

    prepared, warnings = await manim.prepare_scene_media(scene)

    assert warnings == []
    clip_a, clip_b = prepared["elements"][1], prepared["elements"][2]
    assert clip_a["props"]["src"] == MEDIA_SCHEME + manim.clip_key(
        "gradient_descent", {"steps": 6}, 10, style
    )
    # 片段要覆盖从 startAt 起的整段时间。
    assert clip_b["props"]["src"] == MEDIA_SCHEME + manim.clip_key("gaussian", {"mu": 1}, 12, style)
    assert sorted(rendered) == [("gaussian", 12.0), ("gradient_descent", 10.0)]
    # 输入场景不被修改；manim 参数留在元素上，便于之后改参数重渲染。
    assert "src" not in scene["elements"][1]["props"]
    assert clip_a["props"]["manim"] == {"template": "gradient_descent", "params": {"steps": 6}}


async def test_prepare_scene_media_keeps_a_failing_clip_but_renders_the_rest(monkeypatch) -> None:
    async def fake_ensure(name, params, duration, style):
        if name == "gaussian":
            raise manim.ManimError("模板 gaussian 渲染失败：boom")
        key = manim.clip_key(name, params, duration, style)
        return manim.ManimClip(key=key, src=MEDIA_SCHEME + key, duration=8, width=1280, height=720)

    monkeypatch.setattr(manim, "ensure_clip", fake_ensure)
    scene = {
        "duration": 8,
        "elements": [
            _video("bad", "gaussian", {}),
            _video("good", "matrix_transform", {"matrix": [2, 0, 0, 1]}),
        ],
    }

    prepared, warnings = await manim.prepare_scene_media(scene)

    # 失败的元素保持原样（没有 src → 渲染成占位面板），成功的照常回填。
    assert "src" not in prepared["elements"][0]["props"]
    assert prepared["elements"][1]["props"]["src"].startswith(
        MEDIA_SCHEME + "manim/matrix_transform/"
    )
    # 失败条目与 dsl_errors 同一结构：定位到具体元素，信息里带模板错误。
    assert len(warnings) == 1
    assert warnings[0]["path"] == "elements[0].props.manim"
    assert '"bad"' in warnings[0]["message"] and "boom" in warnings[0]["message"]


async def test_prepare_scene_media_returns_the_same_object_without_manim() -> None:
    scene = {
        "duration": 8,
        "elements": [
            {
                "id": "t",
                "type": "text",
                "props": {"x": 0, "y": 0, "width": 1, "height": 1, "text": "a"},
            }
        ],
    }
    prepared, warnings = await manim.prepare_scene_media(scene)
    assert prepared is scene and warnings == []


async def test_prepare_scene_media_leaves_videos_with_an_explicit_src_alone() -> None:
    """已经有 src、不带 manim 的视频（素材库视频）不走渲染。"""
    clip = {
        "id": "footage",
        "type": "video",
        "props": {"x": 0, "y": 0, "width": 10, "height": 10, "src": "media://assets/demo.mp4"},
    }
    prepared, warnings = await manim.prepare_scene_media({"duration": 5, "elements": [clip]})
    assert prepared["elements"][0] is clip and warnings == []
