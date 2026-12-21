"""收获管线的 staging 与回滚（审查 M3 / M4）：

- generate 只落 staging（.harvest/<key>/），工作区不被写进任何生成代码；
- staging 沙箱里生成代码被插入后必须可编译、可解析（检查失败回传清单）；
- 显式 apply 失败时回滚全部半成品登记，工作区回到应用前。

真实仓库只被读取（sandbox 拷贝 / 插桩断言），不写入；跑真实 tsc 的全链由人工验收覆盖。
"""

import ast
import json
import shutil
import subprocess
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


def test_sandbox_typecheck_builds_patched_sandbox(monkeypatch, tmp_path: Path) -> None:
    """沙箱副本里 schema 补了 props 与联合分支、组件文件落位、依赖指到沙箱副本。

    fixture 是自建的迷你仓库（含 node_modules 桩目录，测试数据而非 mock 被测单元）：
    不依赖真实仓库的 workspace 依赖是否安装——CI 只装 Python 依赖时 node_modules
    不存在，此前 _link_node_modules 对缺失的 source 直接 iterdir 崩溃（回归）。
    tsc 本身由人工验收跑（这里替换 _run_status 避免真编译）。
    """
    repo = _seed_workspace(tmp_path)
    (repo / "packages/animation/node_modules/@videomaker").mkdir(parents=True, exist_ok=True)
    for package in ("packages/animation", "packages/scene-dsl"):
        (repo / package / "node_modules").mkdir(parents=True, exist_ok=True)
        (repo / package / "tsconfig.json").write_text('{"compilerOptions": {"noEmit": true}}\n')
        (repo / package / "package.json").write_text('{"name": "stub"}\n')
    (repo / "packages/scene-dsl/tokens").mkdir(parents=True, exist_ok=True)
    (repo / "packages/scene-dsl/tokens/design-tokens.json").write_text("{}\n")
    (repo / "packages/animation/src/registry.ts").write_text("export const x = 1;\n")

    monkeypatch.setattr(harvest_service, "_repo_path", lambda *parts: repo.joinpath(*parts))
    monkeypatch.setattr(harvest_service, "_staging_root", lambda: tmp_path / "harvest")
    monkeypatch.setattr(harvest_service, "_run_status", lambda command, cwd=None: (True, ""))

    staging = tmp_path / "harvest" / "iou_demo"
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
    # 提示词的元素清单（scaffold 会把新类型插进「可用元素类型」）。
    (repo / "apps/api/app/services/prompts.py").write_text(
        '"- 可用元素类型：code, image, video。"\n\n'
        'SECOND = "- 可用元素类型：code, image, video。"\n',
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


# ---------------------------------------------------------------------------
# 真实路径端到端（审查二轮的要求：不 mock 被测单元本身）——
# 对真实仓库的临时克隆跑 stage（真实 tsc）与 apply_and_audit（真实 scaffold /
# 契约检查 / 工作区 tsc / python import），一切都在克隆里发生，真实仓库只读。
# ---------------------------------------------------------------------------


def _conv2d_component() -> dict:
    """数字 key 的组件（M5 回归的端到端形态）：类名 Conv2d，文件 Conv2d.tsx。"""
    return {
        "key": "conv2d",
        "label": "卷积核",
        "desc": "二维卷积核滑动",
        "props_ts": "  conv2d: baseProps.extend({\n    kernel: z.number(),\n  }),",
        "python_props": (
            "class Conv2dProps(BoxProps):\n"
            '    """二维卷积核滑动。"""\n\n    kernel: float | None = None'
        ),
        "component_tsx": "export const Conv2d = () => null;",
        "catalog_props": "kernel：卷积核尺寸",
    }


_OVERLAY_DIRS = (
    "scripts",
    "packages/animation/src",
    "packages/scene-dsl/src",
    "packages/scene-dsl/tokens",
    "apps/api/app",
)
_OVERLAY_FILES = (
    "packages/animation/tsconfig.json",
    "packages/animation/package.json",
    "packages/scene-dsl/tsconfig.json",
    "packages/scene-dsl/package.json",
    "apps/api/pyproject.toml",
    "apps/api/uv.lock",
)


def _sync_working_tree(clone: Path) -> None:
    """把当前工作树的源码覆盖到克隆：被测的是本次改动（未提交），git clone / git
    checkout 拿到的是已提交版本，两者不一致会让测试验证到旧代码。"""
    for rel in _OVERLAY_DIRS:
        shutil.copytree(
            _REPO_ROOT / rel,
            clone / rel,
            dirs_exist_ok=True,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
    for rel in _OVERLAY_FILES:
        shutil.copy2(_REPO_ROOT / rel, clone / rel)


# worktree 检出无法 git clone 时的复制排除项：依赖目录（容器内可能是挂载点）、
# 运行时产物与本地环境文件。只排除无歧义的名字——media / audio / props 这类
# 名字有被跟踪的同名目录（apps/render/public/*），按名字排除会丢克隆内容。
_COPY_IGNORE = shutil.ignore_patterns(
    ".git",
    ".env*",
    "node_modules",
    ".venv",
    ".next",
    ".harvest",
    "renders",
    "__pycache__",
    "*.pyc",
    ".pytest_cache",
    ".ruff_cache",
    "*.tsbuildinfo",
    ".DS_Store",
    "*.log",
    ".codegraph",
    ".playwright-mcp",
    ".zed",
    ".zcode",
)


def _copy_workspace(clone: Path) -> None:
    """git clone 的退化形态：复制工作树后 git init 出快照提交。

    worktree 检出的 .git 是指向主仓库 gitdir 的指针文件；工作树以 bind mount 进容器
    （compose 默认形态）时该 gitdir 不可达，git clone / git rev-parse 都失败。复制 +
    init 语义等价：登记点可 checkout 回滚、未跟踪文件可 clean，断言照常全量执行。
    """
    shutil.copytree(_REPO_ROOT, clone, dirs_exist_ok=True, ignore=_COPY_IGNORE)
    git = ["git", "-c", "user.name=harvest-test", "-c", "user.email=harvest-test@example.invalid"]
    subprocess.run(
        [*git, "init", "--quiet"], cwd=clone, check=True, capture_output=True, timeout=60
    )
    subprocess.run([*git, "add", "-A"], cwd=clone, check=True, capture_output=True, timeout=300)
    subprocess.run(
        [*git, "commit", "--quiet", "-m", "snapshot"],
        cwd=clone,
        check=True,
        capture_output=True,
        timeout=300,
    )


def _clone_workspace(root: Path) -> Path:
    """真实仓库的本地克隆 + node_modules 镜像（依赖沿用真实安装，@videomaker 指向克隆）。"""
    clone = root / "repo"
    try:
        subprocess.run(
            ["git", "clone", "--local", "--no-hardlinks", "--quiet", str(_REPO_ROOT), str(clone)],
            check=True,
            capture_output=True,
            timeout=300,
        )
    except subprocess.CalledProcessError:
        _copy_workspace(clone)
    _sync_working_tree(clone)
    anim = _REPO_ROOT / "packages" / "animation"
    dsl = _REPO_ROOT / "packages" / "scene-dsl"
    harvest_service._link_node_modules(
        anim / "node_modules",
        clone / "packages" / "animation" / "node_modules",
        skip={"@videomaker"},
    )
    harvest_service._link_node_modules(
        dsl / "node_modules", clone / "packages" / "scene-dsl" / "node_modules"
    )
    harvest_service._link_node_modules(
        anim / "node_modules" / "@videomaker",
        clone / "packages" / "animation" / "node_modules" / "@videomaker",
        overrides={"scene-dsl": clone / "packages" / "scene-dsl"},
    )
    return clone


def _reset_clone(clone: Path) -> None:
    """测试之间还原克隆：登记点回到 HEAD，删掉未跟踪的组件实现文件，再覆盖工作树源码。"""
    subprocess.run(
        ["git", "checkout", "--", "."], cwd=clone, check=True, capture_output=True, timeout=60
    )
    subprocess.run(
        ["git", "clean", "-fd", "--", "packages/animation/src/components"],
        cwd=clone,
        check=True,
        capture_output=True,
        timeout=60,
    )
    _sync_working_tree(clone)


def _packages_installed() -> bool:
    """node_modules 镜像的来源：没跑过 pnpm install 的环境（如仅装 Python 的 CI job）跳过。"""
    return (_REPO_ROOT / "packages/animation/node_modules/typescript").exists() and (
        shutil.which("git") is not None
    )


requires_installed = pytest.mark.skipif(
    not _packages_installed(), reason="需要 pnpm install 与 git（克隆与 node_modules 镜像来源）"
)


@pytest.fixture(scope="session")
def real_clone(tmp_path_factory) -> Path:
    """会话级克隆：构建一次，测试之间由 _reset_clone 还原。"""
    if not _packages_installed():
        pytest.skip("需要 pnpm install 与 git（克隆与 node_modules 镜像来源）")
    clone = _clone_workspace(tmp_path_factory.mktemp("harvest-real"))
    return clone


@pytest.fixture
def on_real_clone(monkeypatch, real_clone: Path):
    """把 harvest 的仓库路径指到克隆，并把 staging 指到克隆旁的临时目录。"""
    monkeypatch.setattr(harvest_service, "_repo_path", lambda *parts: real_clone.joinpath(*parts))
    monkeypatch.setattr(
        harvest_service, "_staging_root", lambda: real_clone.parent / "harvest-staging"
    )
    _reset_clone(real_clone)
    yield real_clone
    _reset_clone(real_clone)


@requires_installed
def test_staging_typecheck_compiles_with_real_tsc(on_real_clone: Path) -> None:
    """generate 通道的 staging 检查跑真实 tsc（回归：沙箱缺 scene-dsl/package.json 时
    tsc 报 Cannot find module @videomaker/scene-dsl，三次尝试全失败）。"""
    staging = on_real_clone.parent / "harvest-staging" / "conv2d"
    ok, report = harvest_service._sandbox_typecheck(_conv2d_component(), staging)
    assert ok, report


@requires_installed
def test_apply_and_audit_end_to_end_on_real_repo(on_real_clone: Path) -> None:
    """显式 apply 走真实仓库克隆全链：scaffold → 整块写入 → 契约检查 → 工作区 tsc
    与 python import 全过（tsc RC=0、import 成功、audit 无 FAIL）。组件用数字 key
    （conv2d → Conv2d），同时端到端验证 M5 的类名算法。"""
    passed, steps, audit = harvest_service.apply_and_audit(_conv2d_component())
    assert passed is True, audit
    schema = (on_real_clone / "packages/scene-dsl/src/schema.ts").read_text(encoding="utf-8")
    # 整块替换只产生一个登记块（回归：TODO 注释单行替换会嵌套出第二个 baseProps.extend）。
    assert schema.count("conv2d: baseProps.extend({") == 1
    assert "kernel: z.number()" in schema
    scene_py = (on_real_clone / "apps/api/app/schemas/scene.py").read_text(encoding="utf-8")
    # 整块替换只产生一个 class 头（回归：docstring 单行替换会叠出第二个 class 头）。
    assert scene_py.count("class Conv2dProps(BoxProps):") == 1
    ast.parse(scene_py)  # 必须可解析（回归：IndentationError）
    # 数字 key 的类名与实现文件名（M5）：Conv2d 不是 str.title() 的 Conv2D。
    assert (on_real_clone / "packages/animation/src/components/Conv2d.tsx").exists()
    assert any("整块写入" in step for step in steps)


_APPLY_TOUCHED = (
    *harvest_service._APPLY_FILES,
    "packages/animation/src/components/Conv2d.tsx",
)


def _touched_state(clone: Path) -> dict[str, str | None]:
    state: dict[str, str | None] = {}
    for rel in _APPLY_TOUCHED:
        path = clone / rel
        state[rel] = path.read_text(encoding="utf-8") if path.exists() else None
    return state


@requires_installed
def test_apply_and_audit_rolls_back_on_real_repo(on_real_clone: Path) -> None:
    """失败路径走真实链路回滚：坏的 TSX 让工作区 tsc 失败，所有登记点回到应用前。

    （不比对 git status：克隆带工作树覆盖，覆盖文件相对 HEAD 本来就是「已修改」。）
    """
    broken = _conv2d_component()
    broken["component_tsx"] = "export const Conv2d = ({ tokens }) => { return <g>< unclosed"
    before = _touched_state(on_real_clone)
    passed, steps, audit = harvest_service.apply_and_audit(broken)
    assert passed is False
    assert _touched_state(on_real_clone) == before, "回滚后登记点必须回到应用前"


@requires_installed
def test_apply_twice_replaces_props_on_real_repo(on_real_clone: Path) -> None:
    """修复回路重试：第二次 apply 的 props 就地替换，登记块仍唯一、编译仍过。"""
    first = _conv2d_component()
    passed, steps, audit = harvest_service.apply_and_audit(first)
    assert passed is True, audit

    second = _conv2d_component()
    second["props_ts"] = "  conv2d: baseProps.extend({\n    ratio: z.number(),\n  }),"
    passed, steps, audit = harvest_service.apply_and_audit(second)
    assert passed is True, audit
    schema = (on_real_clone / "packages/scene-dsl/src/schema.ts").read_text(encoding="utf-8")
    assert schema.count("conv2d: baseProps.extend({") == 1
    assert "ratio: z.number()" in schema
    assert "kernel: z.number()" not in schema


@requires_installed
def test_extract_share_package_for_digit_key_on_real_repo(on_real_clone: Path) -> None:
    """登记后的数字 key 组件能提取分享包再重放（回归：import 正则不认 Conv2d.tsx）。"""
    passed, steps, audit = harvest_service.apply_and_audit(_conv2d_component())
    assert passed is True, audit

    package = harvest_service.extract_component_package("conv2d")
    assert package["key"] == "conv2d"
    assert "export const Conv2d" in package["component_tsx"]
    assert "class Conv2dProps(BoxProps):" in package["python_props"]
    assert "conv2d: baseProps.extend({" in package["props_ts"]

    # 提取出来的分享包再应用一次（同 key 覆盖导入），链路仍然全过。
    passed, steps, audit = harvest_service.apply_and_audit(package)
    assert passed is True, audit
    assert harvest_service.apply_generated_component(package)


def _conv_window(bare: bool) -> dict:
    """「提示词字面输出」的 fixture：旧文案「形如 baseProps.extend({ ... })」的两种偏差形态。"""
    expression = "baseProps.extend({\n  window: z.number(),\n  label: z.string(),\n})"
    flat = "conv_window: baseProps.extend({\nwindow: z.number(),\nlabel: z.string(),\n})"
    return {
        "key": "conv_window",
        "label": "卷积窗口",
        "desc": "滑动窗口示意",
        "props_ts": expression if bare else flat,
        "python_props": (
            "class ConvWindowProps(BoxProps):\n"
            '    """滑动窗口示意。"""\n\n    window: float | None = None'
        ),
        "component_tsx": "export const ConvWindow = () => null;",
        "catalog_props": "window：窗口大小",
    }


@requires_installed
def test_apply_and_audit_accepts_bare_expression_props_ts(on_real_clone: Path) -> None:
    """裸表达式 props_ts（提示词字面输出）走真实 apply 链路必须通过（回归：TS1005）。"""
    passed, steps, audit = harvest_service.apply_and_audit(_conv_window(bare=True))
    assert passed is True, audit
    schema = (on_real_clone / "packages/scene-dsl/src/schema.ts").read_text(encoding="utf-8")
    # 归一化成标准条目后整块替换：登记块唯一且带两个空格缩进。
    assert schema.count("conv_window: baseProps.extend({") == 1
    assert "\n  conv_window: baseProps.extend({" in schema
    assert "\n  })," in schema.split("conv_window: baseProps.extend({")[1].split("image:")[0]


@requires_installed
def test_apply_and_audit_accepts_zero_indent_props_ts(on_real_clone: Path) -> None:
    """0 缩进的 key 块走真实 apply 链路必须通过（回归：audit 找不到登记块）。"""
    passed, steps, audit = harvest_service.apply_and_audit(_conv_window(bare=False))
    assert passed is True, audit
    schema = (on_real_clone / "packages/scene-dsl/src/schema.ts").read_text(encoding="utf-8")
    assert schema.count("conv_window: baseProps.extend({") == 1
    assert "\n  conv_window: baseProps.extend({" in schema


@requires_installed
def test_staging_typecheck_accepts_bare_expression_props_ts(on_real_clone: Path) -> None:
    """staging 前置归一化：裸表达式在沙箱里也要编译通过（回归：staging 报 TS1005）。"""
    staging = on_real_clone.parent / "harvest-staging" / "conv_window"
    ok, report = harvest_service._sandbox_typecheck(_conv_window(bare=True), staging)
    assert ok, report
    schema = (staging / "sandbox/packages/scene-dsl/src/schema.ts").read_text(encoding="utf-8")
    assert "\n  conv_window: baseProps.extend({" in schema
