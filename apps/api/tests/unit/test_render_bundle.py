"""预构建 bundle 的源码指纹：设计令牌 JSON 变化必须让指纹失效。"""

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
