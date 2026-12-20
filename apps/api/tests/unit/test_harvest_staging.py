"""收获管线的 staging 与回滚（审查 M3 / M4）：

- generate 只落 staging（.harvest/<key>/），工作区不被写进任何生成代码；
- staging 沙箱里生成代码被插入后必须可编译、可解析（检查失败回传清单）；
- 显式 apply 失败时回滚全部半成品登记，工作区回到应用前。

真实仓库只被读取（sandbox 拷贝 / 插桩断言），不写入；跑真实 tsc 的全链由人工验收覆盖。
"""

import json
import shutil
from pathlib import Path

import pytest

from app.core.config import _REPO_ROOT
from app.services import harvest as harvest_service


@pytest.fixture
def staging_root(monkeypatch, tmp_path: Path) -> Path:
    """staging 目录指到测试临时目录；真实仓库路径保持只读。"""
    root = tmp_path / "harvest"
    root.mkdir()
    monkeypatch.setattr(harvest_service, "_staging_root", lambda: root)
    return root


def _component(key: str = "iou_demo") -> dict:
    return {
        "key": key,
        "label": "IoU 演示",
        "desc": "IoU 双框叠加",
        "props_ts": f"  {key}: baseProps.extend({{\n    value: z.number(),\n  }}),",
        "python_props": f"class {harvest_service.component_class_name(key)}Props(BoxProps):\n"
        '    """IoU 演示。"""\n\n    value: float | None = None',
        "component_tsx": f"export const {harvest_service.component_class_name(key)} = () => null;",
        "catalog_props": "value：IoU 数值",
    }


def test_stage_writes_staging_without_touching_workspace(monkeypatch, staging_root: Path) -> None:
    """stage 把生成物写进 .harvest/<key>/，工作区（真实仓库）不被写入。"""
    real_schema = (_REPO_ROOT / "packages/scene-dsl/src/schema.ts").read_text(encoding="utf-8")
    real_scene_py = (_REPO_ROOT / "apps/api/app/schemas/scene.py").read_text(encoding="utf-8")

    monkeypatch.setattr(
        harvest_service, "_sandbox_typecheck", lambda component, staging: (True, "")
    )
    monkeypatch.setattr(
        harvest_service, "_sandbox_python_check", lambda component, staging: (True, "")
    )
    monkeypatch.setattr(
        harvest_service,
        "_run_status",
        lambda command, cwd=None: (True, f"ok {command[2] if len(command) > 2 else ''}"),
    )

    result = harvest_service.stage_generated_component(_component())

    assert result["passed"] is True
    assert result["checks"] == {"ts": True, "python": True, "purity": True}
    staged = staging_root / "iou_demo"
    assert (
        (staged / "component.tsx")
        .read_text(encoding="utf-8")
        .strip()
        .startswith("export const IouDemo")
    )
    meta = json.loads((staged / "meta.json").read_text(encoding="utf-8"))
    assert meta["key"] == "iou_demo"

    assert (_REPO_ROOT / "packages/scene-dsl/src/schema.ts").read_text(
        encoding="utf-8"
    ) == real_schema
    assert (_REPO_ROOT / "apps/api/app/schemas/scene.py").read_text(
        encoding="utf-8"
    ) == real_scene_py


def test_stage_collects_check_failures_into_report(monkeypatch, staging_root: Path) -> None:
    """三类检查任一失败都要进 report（回传 LLM 的修复指令），passed 为 False。"""
    monkeypatch.setattr(
        harvest_service, "_sandbox_typecheck", lambda component, staging: (False, "error TS2345: x")
    )
    monkeypatch.setattr(
        harvest_service, "_sandbox_python_check", lambda component, staging: (True, "")
    )
    monkeypatch.setattr(
        harvest_service, "_run_status", lambda command, cwd=None: (False, "禁用引用：Math.random")
    )
    result = harvest_service.stage_generated_component(_component())
    assert result["passed"] is False
    assert "TS2345" in result["report"]
    assert "Math.random" in result["report"]


def test_sandbox_python_check_parses_real_scene_py_with_insertions(staging_root: Path) -> None:
    """沙箱 Python 检查用真实 scene.py + 插入生成 props 后必须能解析（真实子进程，只读仓库）。"""
    ok, report = harvest_service._sandbox_python_check(_component(), staging_root / "iou_demo")
    assert ok, report
    sandbox_scene = (staging_root / "iou_demo" / "scene.py").read_text(encoding="utf-8")
    assert "class IouDemoProps(BoxProps):" in sandbox_scene
    assert '"iou_demo": IouDemoProps,' in sandbox_scene


def test_sandbox_typecheck_builds_patched_sandbox(monkeypatch, staging_root: Path) -> None:
    """沙箱副本里 schema 补了 props 与联合分支、组件文件落位、依赖指到沙箱副本。

    tsc 本身由人工验收跑（这里替换 _run_status 避免真编译）。
    """
    staging = staging_root / "iou_demo"
    monkeypatch.setattr(harvest_service, "_run_status", lambda command, cwd=None: (True, ""))
    ok, report = harvest_service._sandbox_typecheck(_component(), staging)
    assert ok, report

    schema = (staging / "sandbox/packages/scene-dsl/src/schema.ts").read_text(encoding="utf-8")
    assert "iou_demo: baseProps.extend({" in schema
    assert 'type: z.literal("iou_demo")' in schema
    component_file = staging / "sandbox/packages/animation/src/components/IouDemo.tsx"
    assert component_file.exists()
    # @videomaker/scene-dsl 指向沙箱副本，编译时用的才是带生成 props 的 schema。
    link = staging / "sandbox/packages/animation/node_modules/@videomaker/scene-dsl"
    assert link.exists()
    assert "sandbox" in str(link.resolve())


def _repo_scripts() -> Path:
    return _REPO_ROOT / "scripts"


def _seed_workspace(tmp_path: Path) -> Path:
    """最小工作区夹具：真实 scaffold 脚本能跑通的锚点文件。"""
    repo = tmp_path / "repo"
    scripts = repo / "scripts"
    scripts.mkdir(parents=True)
    for script in ("scaffold-component.mjs", "component-registry.mjs"):
        shutil.copy2(_repo_scripts() / script, scripts / script)
    (repo / "packages/animation/src").mkdir(parents=True)
    (repo / "packages/animation/src/components").mkdir(parents=True)
    (repo / "packages/scene-dsl/src").mkdir(parents=True)
    (repo / "apps/api/app/schemas").mkdir(parents=True)
    (repo / "apps/api/app/services").mkdir(parents=True)
    (repo / "packages/animation/src/builtins.ts").write_text(
        'import { ImageElement } from "./components/Image";\n'
        'registerElement("image", ImageElement);\n',
        encoding="utf-8",
    )
    (repo / "packages/scene-dsl/src/schema.ts").write_text(
        "export const ELEMENT_PROP_SCHEMAS = {\n"
        "  image: baseProps.extend({\n"
        "    src: z.string(),\n"
        "  }),\n"
        "};\n\n"
        '  z.object({ id: z.string().min(1), type: z.literal("image"), '
        "props: ELEMENT_PROP_SCHEMAS.image.loose() }),\n",
        encoding="utf-8",
    )
    (repo / "apps/api/app/schemas/scene.py").write_text(
        "class FeatureMapFocus(_Base):\n"
        "    label: str | None = None\n\n\n"
        "def validate_scene(data):\n"
        "    return data\n\n\n"
        "ELEMENT_PROP_MODELS = {\n"
        '    "feature_map": FeatureMapProps,\n'
        "}\n",
        encoding="utf-8",
    )
    (repo / "apps/api/app/services/catalog.py").write_text(
        "ELEMENT_CATALOG = {\n"
        '    "feature_map": {\n'
        '        "desc": "特征图",\n'
        '        "props": "TODO：列出可编辑的 props 与取值",\n'
        "    },\n"
        "}\n",
        encoding="utf-8",
    )
    return repo


@pytest.fixture
def workspace(monkeypatch, tmp_path: Path) -> Path:
    """apply/回滚测试的迷你工作区：_repo_path 指向夹具仓库。"""
    repo = _seed_workspace(tmp_path)
    monkeypatch.setattr(harvest_service, "_repo_path", lambda *parts: repo.joinpath(*parts))
    return repo


def _workspace_state(repo: Path) -> dict[str, str | None]:
    paths = {
        "packages/scene-dsl/src/schema.ts",
        "apps/api/app/schemas/scene.py",
        "apps/api/app/services/catalog.py",
        "packages/animation/src/builtins.ts",
        "packages/animation/src/components/IouDemo.tsx",
    }
    state: dict[str, str | None] = {}
    for rel in paths:
        path = repo / rel
        state[rel] = path.read_text(encoding="utf-8") if path.exists() else None
    return state


def test_apply_and_audit_passes_and_writes_workspace(workspace: Path, monkeypatch) -> None:
    monkeypatch.setattr(harvest_service, "audit_component", lambda key: (True, "audit passed"))
    monkeypatch.setattr(harvest_service, "_workspace_checks", lambda: (True, ""))

    passed, steps, audit = harvest_service.apply_and_audit(_component())
    assert passed is True
    component_file = workspace / "packages/animation/src/components/IouDemo.tsx"
    assert component_file.exists()
    schema = (workspace / "packages/scene-dsl/src/schema.ts").read_text(encoding="utf-8")
    assert "iou_demo: baseProps.extend({" in schema
    scene_py = (workspace / "apps/api/app/schemas/scene.py").read_text(encoding="utf-8")
    assert "class IouDemoProps(BoxProps):" in scene_py


def test_apply_and_audit_rolls_back_on_failed_audit(workspace: Path, monkeypatch) -> None:
    """门禁失败：全部登记点回滚到 apply 前，新增的组件文件删除（不留半成品）。"""
    before = _workspace_state(workspace)
    monkeypatch.setattr(
        harvest_service, "audit_component", lambda key: (False, "FAIL scene.ts: props 缺失")
    )

    passed, steps, audit = harvest_service.apply_and_audit(_component())
    assert passed is False
    assert "FAIL" in audit
    after = _workspace_state(workspace)
    assert after == before, "门禁失败必须回滚半成品登记"


def test_apply_and_audit_rolls_back_on_workspace_check_failure(
    workspace: Path, monkeypatch
) -> None:
    """契约检查过了、工作区编译失败：同样回滚（生成代码不能以坏状态留在工作区）。"""
    before = _workspace_state(workspace)
    monkeypatch.setattr(harvest_service, "audit_component", lambda key: (True, "audit passed"))
    monkeypatch.setattr(
        harvest_service,
        "_workspace_checks",
        lambda: (False, "packages/animation tsc 失败：error TS"),
    )

    passed, steps, audit = harvest_service.apply_and_audit(_component())
    assert passed is False
    assert "tsc 失败" in audit
    assert _workspace_state(workspace) == before


def test_apply_replaces_existing_props_block(workspace: Path) -> None:
    """props 已存在（修复回路第二次写入 / 覆盖导入）：就地替换，不再「跳过」。"""
    first = _component()
    first["props_ts"] = "  iou_demo: baseProps.extend({\n    value: z.number(),\n  }),"
    harvest_service.apply_generated_component(first)
    schema_with_v1 = (workspace / "packages/scene-dsl/src/schema.ts").read_text(encoding="utf-8")
    assert "value: z.number()" in schema_with_v1

    second = _component()
    second["props_ts"] = "  iou_demo: baseProps.extend({\n    ratio: z.number(),\n  }),"
    harvest_service.apply_generated_component(second)
    schema_with_v2 = (workspace / "packages/scene-dsl/src/schema.ts").read_text(encoding="utf-8")
    assert "ratio: z.number()" in schema_with_v2
    assert "value: z.number()" not in schema_with_v2
