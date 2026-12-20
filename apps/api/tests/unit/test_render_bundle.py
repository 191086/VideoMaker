"""预构建 bundle 的源码指纹：设计令牌 JSON 变化必须让指纹失效；渲染前的静态资源同步。"""

import os
from types import SimpleNamespace

import pytest

import app.services.render as render_service

_TOKENS_FILE = "packages/scene-dsl/tokens/design-tokens.json"


def _write(path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


@pytest.fixture
def fake_repo(tmp_path, monkeypatch):
    """最小化的仓库骨架：只包含指纹会扫描的几个目录。"""
    render_dir = tmp_path / "apps" / "render"
    _write(render_dir / "src" / "index.ts", "export {};\n")
    _write(tmp_path / "packages" / "animation" / "src" / "index.ts", "export {};\n")
    _write(tmp_path / "packages" / "scene-dsl" / "src" / "tokens.ts", "export {};\n")
    _write(tmp_path / _TOKENS_FILE, '{"color": {"accent": {"value": "#34D399"}}}\n')
    monkeypatch.setattr(
        render_service,
        "get_settings",
        lambda: SimpleNamespace(render_app_dir=str(render_dir)),
    )
    return tmp_path


def test_bundle_fingerprint_covers_design_tokens(fake_repo) -> None:
    """令牌 JSON 被 scene-dsl 直接 import 进 bundle：只改它也要重新 bundle。"""
    before = render_service._bundle_fingerprint()
    _write(fake_repo / _TOKENS_FILE, '{"color": {"accent": {"value": "#A78BFA"}}}\n')
    assert render_service._bundle_fingerprint() != before


def test_bundle_fingerprint_covers_render_sources(fake_repo) -> None:
    before = render_service._bundle_fingerprint()
    _write(fake_repo / "packages" / "scene-dsl" / "src" / "tokens.ts", "export const x = 1;\n")
    assert render_service._bundle_fingerprint() != before


def test_bundle_fingerprint_ignores_files_outside_render_inputs(fake_repo) -> None:
    """不进入 bundle 的文件不影响指纹，避免无谓地重新 bundle。"""
    before = render_service._bundle_fingerprint()
    _write(fake_repo / "apps" / "api" / "app" / "main.py", "print('changed')\n")
    _write(fake_repo / "packages" / "scene-dsl" / "README.md", "# docs\n")
    assert render_service._bundle_fingerprint() == before


def test_sync_static_assets_copies_only_what_this_render_needs(tmp_path, monkeypatch) -> None:
    """渲染前把本次用到的音频与媒体补进 bundle 的 public/。

    bundle 的 public/ 是构建时的快照，渲染前才安装的旁白音频与媒体不在里面；每次调用 Remotion
    之前按本次 props 补齐，别的镜头的文件与远程地址都不涉及。
    """
    source = tmp_path / "app" / "public"
    bundle = tmp_path / "bundle"
    _write(source / "audio" / "shot_1.mp3", "audio-bytes")
    _write(source / "audio" / "shot_2.mp3", "other-audio")
    _write(source / "media" / "manim__gd__abc.mp4", "clip-bytes")
    _write(source / "media" / "assets__p.png", "image-bytes")
    # bundle 的快照里留着一份旧的片段（比如之前被测试写坏的 16 字节占位文件）。
    _write(bundle / "public" / "media" / "manim__gd__abc.mp4", "stale")
    monkeypatch.setattr(
        render_service,
        "get_settings",
        lambda: SimpleNamespace(render_app_dir=str(tmp_path / "app")),
    )
    props = {
        "audioSrc": "audio/shot_1.mp3",
        "scene": {
            "elements": [
                {"type": "video", "props": {"src": "media://manim/gd/abc.mp4"}},
                {"type": "image", "props": {"src": "media://assets/p.png"}},
                {"type": "image", "props": {"src": "https://example.com/remote.png"}},
            ]
        },
    }

    synced = render_service.sync_static_assets(bundle, props)

    assert set(synced) == {"audio/shot_1.mp3", "media/manim__gd__abc.mp4", "media/assets__p.png"}
    assert (bundle / "public" / "audio" / "shot_1.mp3").read_text() == "audio-bytes"
    assert (bundle / "public" / "media" / "assets__p.png").read_text() == "image-bytes"
    # bundle 里的旧快照被源码里的现行版本替换；源码里多余的文件（别的镜头的音频）不拷。
    assert (bundle / "public" / "media" / "manim__gd__abc.mp4").read_text() == "clip-bytes"
    assert not (bundle / "public" / "audio" / "shot_2.mp3").exists()
    # 再同步一次：都已在位且没有变化，不再拷贝。
    assert render_service.sync_static_assets(bundle, props) == []

    # 源文件更新过要重新拷进 bundle：只看「存在」会让 bundle 一直用旧快照
    # （重新配音后导出仍是旧配音；被测试写坏的片段一直留在 bundle 里，真实导出渲染失败）。
    _write(source / "audio" / "shot_1.mp3", "re-dubbed-audio")
    assert render_service.sync_static_assets(bundle, props) == ["audio/shot_1.mp3"]
    assert (bundle / "public" / "audio" / "shot_1.mp3").read_text() == "re-dubbed-audio"
    # 大小相同但修改时间变了（同时长、同码率的另一次配音）也算更新。
    later = (source / "audio" / "shot_1.mp3").stat().st_mtime + 10
    os.utime(source / "audio" / "shot_1.mp3", (later, later))
    assert render_service.sync_static_assets(bundle, props) == ["audio/shot_1.mp3"]
    assert render_service.sync_static_assets(bundle, props) == []
