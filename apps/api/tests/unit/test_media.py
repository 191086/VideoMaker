"""视频元素与媒体引用（PRD §5.3 / §9.3）：Scene 校验、媒体 key 规则、Range 解析与导出前的媒体安装。

规则与 packages/animation/src/video.ts 等价，这里的用例与 TS 侧 video.test.ts 使用相同的输入与期望。
"""

import io
from types import SimpleNamespace

import pytest

import app.services.render as render_service
from app.api.media import parse_range
from app.core.media import (
    guess_content_type,
    is_media_ref,
    media_file_name,
    media_key,
    media_refs,
)
from app.schemas.scene import validate_scene


def _scene(video_props: dict, extra_elements: list | None = None) -> dict:
    return {
        "scene_id": "shot_1",
        "title": "示例",
        "duration": 6,
        "canvas": {"width": 1080, "height": 1920},
        "elements": [
            {
                "id": "clip",
                "type": "video",
                "props": {"x": 100, "y": 400, "width": 880, "height": 620, **video_props},
            },
            *(extra_elements or []),
        ],
        "animations": [],
    }


def test_video_props_are_normalized_with_defaults() -> None:
    result = validate_scene(
        _scene(
            {
                "src": "media://manim/gd/abc.mp4",
                "manim": {"template": "gradient_descent", "params": {"lr": 0.1}},
            }
        )
    )
    assert result.success, result.issue_lines()
    props = result.scene["elements"][0]["props"]
    assert props["src"] == "media://manim/gd/abc.mp4"
    # 默认值被补齐：等比缩放contain、从视频 0 秒开始对齐场景。
    assert props["fit"] == "contain"
    assert props["startAt"] == 0
    assert props["manim"] == {"template": "gradient_descent", "params": {"lr": 0.1}}
    # 没有 manim 时不写入该字段。
    plain = validate_scene(
        _scene({"src": "https://example.com/demo.mp4", "fit": "cover", "startAt": 1.5})
    )
    assert plain.success, plain.issue_lines()
    plain_props = plain.scene["elements"][0]["props"]
    assert "manim" not in plain_props
    assert plain_props["fit"] == "cover"
    assert plain_props["startAt"] == 1.5


@pytest.mark.parametrize(
    ("props", "path"),
    [
        ({}, "elements[0].props"),
        ({"src": "x", "startAt": -1}, "elements[0].props.startAt"),
        ({"src": "x", "fit": "fill"}, "elements[0].props.fit"),
        ({"src": "x", "manim": {"params": {}}}, "elements[0].props.manim.template"),
    ],
)
def test_video_props_reject_invalid_values(props: dict, path: str) -> None:
    result = validate_scene(_scene(props))
    assert not result.success
    assert result.issues[0].path == path, result.issue_lines()


def test_video_without_src_is_valid_only_with_manim() -> None:
    """带 manim 的视频可以先不给 src：服务端渲染后回填。"""
    result = validate_scene(
        _scene({"manim": {"template": "gradient_descent", "params": {"steps": 4}}})
    )
    assert result.success, result.issue_lines()
    assert "src" not in result.scene["elements"][0]["props"]
    # 两者都没有时报错定位到元素 props，并说明两种补法。
    missing = validate_scene(_scene({}))
    assert not missing.success
    assert missing.issues[0].path == "elements[0].props"
    assert "src" in missing.issues[0].message and "manim" in missing.issues[0].message


def test_media_reference_rules_match_the_typescript_side() -> None:
    assert is_media_ref("media://manim/gd/abc.mp4") is True
    assert is_media_ref("https://example.com/a.mp4") is False
    assert is_media_ref(None) is False
    assert media_key("media://manim/gd/abc.mp4") == "manim/gd/abc.mp4"
    assert media_key("https://example.com/a.mp4") == "https://example.com/a.mp4"
    assert media_file_name("manim/gd/abc.mp4") == "manim__gd__abc.mp4"
    assert media_file_name("assets/图 1.png") == "assets__图_1.png"
    # 落成的文件名不含路径分隔符，不会逃出静态目录。
    assert "/" not in media_file_name("../../etc/passwd")


def test_media_refs_collects_image_and_video_keys_in_order() -> None:
    scene = _scene(
        {"src": "media://manim/gd/abc.mp4"},
        extra_elements=[
            {
                "id": "img",
                "type": "image",
                "props": {"x": 0, "y": 0, "width": 10, "height": 10, "src": "media://assets/p.png"},
            },
            {
                "id": "t",
                "type": "text",
                "props": {"x": 0, "y": 0, "width": 10, "height": 10, "text": "media://不是地址"},
            },
            {
                "id": "remote",
                "type": "video",
                "props": {
                    "x": 0,
                    "y": 0,
                    "width": 10,
                    "height": 10,
                    "src": "https://example.com/a.mp4",
                },
            },
            {
                "id": "again",
                "type": "video",
                "props": {"x": 0, "y": 0, "width": 10, "height": 10, "src": "media://assets/p.png"},
            },
        ],
    )
    assert media_refs(scene) == ["manim/gd/abc.mp4", "assets/p.png"]
    assert media_refs({}) == []


@pytest.mark.parametrize(
    ("header", "size", "expected"),
    [
        (None, 1000, None),
        ("bytes=0-", 1000, (0, 999)),
        ("bytes=200-499", 1000, (200, 499)),
        ("bytes=900-", 1000, (900, 999)),
        ("bytes=950-5000", 1000, (950, 999)),
        ("bytes=-100", 1000, (900, 999)),
        ("bytes=0-0", 1000, (0, 0)),
    ],
)
def test_parse_range(header: str | None, size: int, expected: tuple[int, int] | None) -> None:
    assert parse_range(header, size) == expected


@pytest.mark.parametrize(
    "header",
    ["bytes=1000-", "bytes=1200-1300", "bytes=500-100", "bytes=-0", "chunks=0-1", "bytes="],
)
def test_parse_range_rejects_unsatisfiable_or_malformed(header: str) -> None:
    with pytest.raises(ValueError):
        parse_range(header, 1000)


def test_guess_content_type() -> None:
    assert guess_content_type("manim/gd/abc.mp4") == "video/mp4"
    assert guess_content_type("assets/图.png") == "image/png"
    assert guess_content_type("noext") == "application/octet-stream"


class _FakeStorage:
    def __init__(self, objects: dict[str, bytes]) -> None:
        self._objects = objects
        self.reads: list[tuple[str, int, int | None]] = []

    def get_bytes(self, key: str) -> bytes:
        self.reads.append((key, 0, None))
        return self._objects[key]

    def open_stream(self, key: str, *, offset: int = 0, length: int | None = None):
        self.reads.append((key, offset, length))
        data = self._objects[key][offset : None if length is None else offset + length]
        return io.BytesIO(data)

    def stat(self, key: str):
        if key not in self._objects:
            raise LookupError(key)
        return SimpleNamespace(size=len(self._objects[key]))


@pytest.fixture
def media_env(tmp_path, monkeypatch):
    """渲染目录指向临时目录，存储换成内存实现。"""
    storage = _FakeStorage(
        {
            "manim/gd/abc.mp4": b"\x00\x00\x00\x18ftypmp42" + b"v" * 40,
            "assets/p.png": b"\x89PNG" + b"p" * 10,
        }
    )
    monkeypatch.setattr(
        render_service,
        "get_settings",
        lambda: SimpleNamespace(render_app_dir=str(tmp_path / "render")),
    )
    monkeypatch.setattr(render_service, "get_storage", lambda: storage)
    return storage


def test_install_media_for_render_places_objects_under_public_media(media_env) -> None:
    scene = _scene(
        {"src": "media://manim/gd/abc.mp4"},
        extra_elements=[
            {
                "id": "img",
                "type": "image",
                "props": {"x": 0, "y": 0, "width": 10, "height": 10, "src": "media://assets/p.png"},
            },
            {
                "id": "remote",
                "type": "video",
                "props": {
                    "x": 0,
                    "y": 0,
                    "width": 10,
                    "height": 10,
                    "src": "https://example.com/a.mp4",
                },
            },
        ],
    )
    installed = render_service.install_media_for_render(scene)
    # 文件名与 Remotion 侧 resolveMediaSrc 的规则一致：media/<key 压平>。
    assert installed == ["manim__gd__abc.mp4", "assets__p.png"]
    media_dir = render_service.media_public_dir()
    assert (media_dir / "manim__gd__abc.mp4").read_bytes() == media_env.get_bytes(
        "manim/gd/abc.mp4"
    )
    assert (media_dir / "assets__p.png").exists()
    # 场景本身不被改写：media:// 引用原样保留。
    assert scene["elements"][0]["props"]["src"] == "media://manim/gd/abc.mp4"
    # 已存在的文件不重复下载。
    media_env.reads.clear()
    render_service.install_media_for_render(scene)
    assert media_env.reads == []
    # 本地这一份与对象大小不一致（被截断、或被别的流程换成了占位内容）时重新下载：
    # 只看「文件存在」会让坏文件一直留着，导出时 Remotion 报 moov atom not found。
    (media_dir / "manim__gd__abc.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42fake")
    render_service.install_media_for_render(scene)
    assert [key for key, _, _ in media_env.reads] == ["manim/gd/abc.mp4"]
    assert (media_dir / "manim__gd__abc.mp4").read_bytes() == media_env.get_bytes(
        "manim/gd/abc.mp4"
    )


def test_render_directories_are_isolated_in_tests(tmp_path) -> None:
    """任何测试都不往真实的 apps/render/public 与 renders/ 里写文件。

    回归：e2e 的 AI 优化回路渲染静帧前会把场景引用的媒体装进 public/media，
    假的 Manim 片段就这样留在了真实目录里，之后真实导出拿到同名文件渲染失败。
    """
    for path in (
        render_service.media_public_dir(),
        render_service.audio_public_dir(),
        render_service.renders_root(),
    ):
        assert path.is_relative_to(tmp_path), path


def test_every_storage_call_site_is_isolated_in_tests() -> None:
    """任何测试都不触碰 MinIO：直接调用 get_storage() 的模块必须都在 conftest 的替换名单里。

    漏掉哪个模块，它的测试就会连到真实 bucket
    （项目复制接上素材时就这样把 copy 打到了开发环境的 MinIO）。
    """
    import re
    from pathlib import Path

    from tests.conftest import _STORAGE_MODULES

    app_dir = Path(__file__).resolve().parents[2] / "app"
    callers = set()
    for path in app_dir.rglob("*.py"):
        # storage.py 是 get_storage 的定义处。
        if path.name != "storage.py" and re.search(
            r"\bget_storage\(\)", path.read_text(encoding="utf-8")
        ):
            callers.add(".".join(path.relative_to(app_dir.parent).with_suffix("").parts))
    assert callers == set(_STORAGE_MODULES), (
        "有模块直接调用了 get_storage() 但不在 tests/conftest.py 的 _STORAGE_MODULES 里，"
        "它的测试会触碰真实 MinIO"
    )
