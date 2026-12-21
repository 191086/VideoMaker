"""收获管线（PRD §5.4 / 第四阶段）：把 LLM 生成的组件代码应用到仓库并跑门禁。

流程（PRD 的约束是硬性的——生成的组件是仓库代码、构建期注册，不在运行时执行未评审代码）：
1. 导演按 COMPONENT_SYSTEM 生成登记代码（key / props / TSX 实现 / Python 模型 / 目录说明）；
2. **staging（生成通道）**：生成物先落 `.harvest/<key>/`（git 忽略），在一个沙箱副本
   （packages 源码的拷贝 + 生成代码插入）里跑编译与静态纯度检查——dev server（uvicorn
   --reload / next dev）不会热加载任何生成代码，渲染也不发生。失败把问题清单回传 LLM
   修复（重试上限内）；通过则把包返回给前端，由用户显式应用。
3. **apply（显式应用通道）**：`apply_and_audit` 把包写进工作区登记点（scaffold 幂等 +
   已有 props 就地替换），跑契约检查与工作区编译；任何一步失败都回滚半成品登记，
   工作区回到应用前的内容。

应用只发生在工作区（未提交的 git 变更）：人工评审的对象是资产，评审通过后才提交——
「不在浏览器或渲染进程中执行未经评审的代码」由构建期注册 + staging 保证。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import textwrap
import threading
from pathlib import Path

from app.core.config import get_settings


class HarvestError(RuntimeError):
    """组件应用或门禁失败：message 是可以直接反馈给 LLM / 用户的问题清单。"""


def component_class_name(key: str) -> str:
    """snake_case key → PascalCase 类名：与 scaffold-component.mjs 同一算法。

    数字不触发新词边界（"conv2d" → "Conv2d" 不是 "Conv2D"）——登记链两侧（这里与
    scaffold / component-registry 脚本）必须对同一个 key 算出同一个类名，否则数字类
    key（conv2d / l1loss …）的 props 类与实现文件会分叉、audit 与 apply 互相找不到。
    """
    return "".join(part[:1].upper() + part[1:] for part in key.split("_"))


def _run(command: list[str], cwd: Path | None = None) -> str:
    result = subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=300)
    return result.stdout + ("\n" + result.stderr if result.returncode != 0 else "")


def _run_status(command: list[str], cwd: Path | None = None) -> tuple[bool, str]:
    result = subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=600)
    ok = result.returncode == 0
    text = result.stdout if ok else f"{result.stdout}\n{result.stderr}"
    return ok, text.strip()


def _repo_path(*parts: str) -> Path:
    return get_settings().repo_root.joinpath(*parts)


def _staging_root() -> Path:
    """生成物的 staging 目录（仓库根 .harvest/，gitignore）：显式 apply 前生成物只落在这里。"""
    return _repo_path(".harvest")


# apply 会触碰的工作区登记点（回滚快照清单）；组件实现文件单独处理（可能是新文件）。
_APPLY_FILES = (
    "packages/scene-dsl/src/schema.ts",
    "apps/api/app/schemas/scene.py",
    "apps/api/app/services/catalog.py",
    "packages/animation/src/builtins.ts",
    "apps/api/app/services/prompts.py",
    "apps/api/app/services/layouts.py",
    "packages/animation/src/layouts.ts",
)


def normalize_props_entry(key: str, props_ts: str) -> str:
    """把 LLM 输出的 props 片段归一化成标准登记条目（两个空格缩进的完整 `<key>: ... }),`）。

    容忍真实 LLM 的常见偏差（核验实测：提示词写「形如 baseProps.extend({ ... })」时，
    模型按字面输出裸表达式 → staging 报 TS1005、0 缩进 key 块 → audit 找不到登记块）：
    - 裸表达式（无 `<key>:` 前缀）→ 补上 key 前缀；
    - 0 / 4 空格缩进 → 统一为「首行 2 空格、字段体 4 空格、闭行 2 空格」；
    - 结尾缺逗号 / 多出分号 → 统一为 `}),`；
    - 偶发的 Markdown 代码围栏 → 剥掉。
    """
    text = props_ts.strip()
    if not text:
        return text
    if text.startswith("```"):
        text = "\n".join(
            line for line in text.splitlines() if not line.strip().startswith("```")
        ).strip()

    lines = text.splitlines()
    if not re.match(r"^[\w$]+\s*:", lines[0]):
        # 裸表达式：补 key 前缀成登记条目。
        lines = [f"{key}: {lines[0].lstrip()}", *lines[1:]]

    # 分三段重排：首行（登记条目头）2 空格、字段体 4 空格（保留相对缩进）、闭行
    # （最后一条非空行，形如 `}),`）2 空格——整块替换与 staging 插入的锚点正则都按
    # `\n  }),` 收块。
    last_content = max(index for index, line in enumerate(lines) if line.strip())
    middle = [line for line in lines[1:last_content] if line.strip()]
    base_indent = min((len(line) - len(line.lstrip()) for line in middle), default=0)
    rebuilt = ["  " + lines[0].lstrip()]
    for line in lines[1:last_content]:
        if not line.strip():
            rebuilt.append("")
        else:
            trimmed = line[min(base_indent, len(line) - len(line.lstrip())) :]
            rebuilt.append("    " + trimmed)
    if last_content > 0:
        # 单行的裸表达式没有独立闭行：首行兼作闭行，不重复追加。
        rebuilt.append("  " + lines[last_content].lstrip())
    text = "\n".join(rebuilt).rstrip()

    # 结尾统一为 `}),`：剥掉多余分号 / 空白，缺逗号补上。
    if not text.endswith("),"):
        text = text.rstrip(";").rstrip()
        if not text.endswith(","):
            text += ","
    return text


def normalize_generated_component(component: dict) -> dict:
    """LLM 输出的防御性归一化：props_ts 变成标准登记条目、python_props 顶格。"""
    normalized = dict(component)
    if isinstance(normalized.get("props_ts"), str):
        normalized["props_ts"] = normalize_props_entry(
            str(component.get("key") or ""), normalized["props_ts"]
        )
    if isinstance(normalized.get("python_props"), str):
        normalized["python_props"] = textwrap.dedent(normalized["python_props"]).strip()
    return normalized


def apply_generated_component(component: dict) -> list[str]:
    """把 LLM 生成的组件应用到仓库，返回执行的步骤清单。

    scaffold 是幂等的：失败重试时已存在的登记会被跳过，只补缺失的部分。
    抛 HarvestError 表示 scaffold 本身失败（锚点漂移等），需要人工处理。
    """
    component = normalize_generated_component(component)
    key = component["key"]
    label = component.get("label") or key
    desc = component.get("desc") or label
    steps: list[str] = []

    output = _run(
        ["node", "scripts/scaffold-component.mjs", key, f"{label}：{desc}"],
        cwd=_repo_path(),
    )
    steps.append(f"scaffold: {output.strip().splitlines()[-1] if output.strip() else 'done'}")

    # props 定义：无论 scaffold 的 TODO 占位在不在，都按锚点做「整块替换」——把 TODO
    # 注释行单独换成完整 props_ts 会嵌套出第二个 baseProps.extend（语法错误），docstring
    # 单独换会叠出第二个 class 头（IndentationError）。整块替换保证登记块唯一、缩进不变。
    schema_ts = _repo_path("packages", "scene-dsl", "src", "schema.ts")
    source = schema_ts.read_text(encoding="utf-8")
    props_block = re.search(
        rf"^  {re.escape(key)}: baseProps\.extend\(\{{\n.*?\n  \}}\),",
        source,
        re.MULTILINE | re.DOTALL,
    )
    if props_block:
        source = (
            source[: props_block.start()]
            # 只去尾部空白：块首行的两级缩进是登记块的一部分，strip 掉之后 scaffold 的
            # 幂等检查（找 "\n  <key>: baseProps.extend({"）会失配、重跑插出重复块。
            + component["props_ts"].rstrip()
            + source[props_block.end() :]
        )
        schema_ts.write_text(source, encoding="utf-8")
        steps.append("schema.ts: props 整块写入")
    else:
        steps.append("schema.ts: 没找到 props 块（scaffold 失败或锚点漂移），留给契约检查报错")

    python_file = _repo_path("apps", "api", "app", "schemas", "scene.py")
    source = python_file.read_text(encoding="utf-8")
    class_pattern = (
        rf"^class {re.escape(component_class_name(key))}Props\(BoxProps\):\n"
        rf".*?(?=\n\nclass |\n\ndef )"
    )
    class_block = re.search(class_pattern, source, re.MULTILINE | re.DOTALL)
    if class_block:
        # 匹配止于下一个顶层定义之前（其后是原有的两个空行）：替换体不带头尾空行，
        # 块间距离由原文保持。
        source = (
            source[: class_block.start()]
            + component["python_props"].strip()
            + source[class_block.end() :]
        )
        python_file.write_text(source, encoding="utf-8")
        steps.append("scene.py: props 类整块写入")
    else:
        steps.append("scene.py: 没找到 props 类（scaffold 失败或锚点漂移），留给契约检查报错")

    # 组件实现：覆盖 scaffold 的占位文件。
    class_name = component_class_name(key)
    component_file = _repo_path("packages", "animation", "src", "components", f"{class_name}.tsx")
    component_file.write_text(component["component_tsx"].strip() + "\n", encoding="utf-8")
    steps.append(f"{class_name}.tsx: 实现写入")

    # 目录条目：替换占位的 props 说明。
    catalog = _repo_path("apps", "api", "app", "services", "catalog.py")
    source = catalog.read_text(encoding="utf-8")
    todo = '"props": "TODO：列出可编辑的 props 与取值",'
    if todo in source:
        source = source.replace(todo, f'"props": {json_dumps(component["catalog_props"])},', 1)
        catalog.write_text(source, encoding="utf-8")
        steps.append("catalog.py: props 说明写入")

    return steps


def json_dumps(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)


# ---------------------------------------------------------------------------
# staging（生成通道）：生成物落 .harvest/<key>/，沙箱里跑编译与纯度检查
# ---------------------------------------------------------------------------


def stage_generated_component(component: dict) -> dict:
    """把 LLM 生成的组件落到 staging，并在沙箱副本里做检查；工作区一个字节都不动。

    沙箱 = packages 源码的拷贝 + 生成代码插入（schema 两侧补登记、组件文件落位）：
    tsc 只编译不执行、Python 侧只 ast.parse、TSX 用 scripts/check-generated-component
    做 AST 静态检查（导出 / 非纯调用 / 令牌幻觉）。返回 checks 与 passed，失败时
    report 是可以直接喂回 LLM 的问题清单。
    """
    component = normalize_generated_component(component)
    key = component["key"]
    class_name = component_class_name(key)
    staging = _staging_root() / key
    staging.mkdir(parents=True, exist_ok=True)
    (staging / "component.tsx").write_text(
        component["component_tsx"].strip() + "\n", encoding="utf-8"
    )
    (staging / "meta.json").write_text(
        json.dumps(
            {
                "key": key,
                "label": component.get("label") or key,
                "desc": component.get("desc") or component.get("label") or key,
                "catalog_props": component.get("catalog_props"),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    checks: dict[str, bool] = {}
    problems: list[str] = []

    ts_ok, ts_report = _sandbox_typecheck(component, staging)
    checks["ts"] = ts_ok
    if not ts_ok:
        problems.append("TypeScript 编译失败（沙箱副本）：\n" + ts_report)

    py_ok, py_report = _sandbox_python_check(component, staging)
    checks["python"] = py_ok
    if not py_ok:
        problems.append("Python props 语法检查失败：\n" + py_report)

    purity_ok, purity_report = _run_status(
        [
            "node",
            "scripts/check-generated-component.mjs",
            str(staging / "component.tsx"),
            key,
            class_name,
        ],
        cwd=_repo_path(),
    )
    checks["purity"] = purity_ok
    if not purity_ok:
        problems.append("组件导出 / 纯度 / 令牌引用检查失败：\n" + purity_report)

    return {
        "key": key,
        "class_name": class_name,
        "staging": str(staging),
        "checks": checks,
        "passed": all(checks.values()),
        "report": "\n\n".join(problems),
    }


def _sandbox_typecheck(component: dict, staging: Path) -> tuple[bool, str]:
    """搭沙箱副本并跑 tsc：生成代码的插入与真实 apply 用同一组锚点，编译不执行。"""
    # 独立自足地归一化：这个函数也被 stage 之外的路径（回归测试）直接调用。
    component = normalize_generated_component(component)
    sandbox = staging / "sandbox"
    if sandbox.exists():
        shutil.rmtree(sandbox, ignore_errors=True)
    anim = _repo_path("packages", "animation")
    dsl = _repo_path("packages", "scene-dsl")
    shutil.copytree(anim / "src", sandbox / "packages" / "animation" / "src")
    shutil.copytree(dsl / "src", sandbox / "packages" / "scene-dsl" / "src")
    shutil.copytree(dsl / "tokens", sandbox / "packages" / "scene-dsl" / "tokens")
    shutil.copy2(anim / "tsconfig.json", sandbox / "packages" / "animation" / "tsconfig.json")
    shutil.copy2(dsl / "tsconfig.json", sandbox / "packages" / "scene-dsl" / "tsconfig.json")
    # package.json 必须带上：tsc 的 bundler 解析按它定位 @videomaker/scene-dsl 的入口
    # （types/exports 字段），缺了就是 Cannot find module（审查二轮实测）。
    for package in (anim, dsl):
        source = package / "package.json"
        if source.exists():
            shutil.copy2(source, sandbox / "packages" / package.name / "package.json")

    sandbox_anim = sandbox / "packages" / "animation"
    sandbox_dsl = sandbox / "packages" / "scene-dsl"
    # animation 的 @videomaker/scene-dsl 依赖指到沙箱副本（带生成 props 的 schema），
    # 否则 ElementComponent<"key"> 的约束编译不过。
    _link_node_modules(anim / "node_modules", sandbox_anim / "node_modules", skip={"@videomaker"})
    _link_node_modules(dsl / "node_modules", sandbox_dsl / "node_modules")
    _link_node_modules(
        anim / "node_modules" / "@videomaker",
        sandbox_anim / "node_modules" / "@videomaker",
        overrides={"scene-dsl": sandbox_dsl},
    )

    # schema.ts：props 块 + elementSchema 联合分支（与 scaffold 相同锚点）。
    schema_source = (sandbox_dsl / "src" / "schema.ts").read_text(encoding="utf-8")
    schema_source = schema_source.replace(
        "  image: baseProps.extend({",
        # rstrip 保留块首行的缩进（与 apply 的整块替换同一约定，见 apply_generated_component）。
        component["props_ts"].rstrip() + "\n\n  image: baseProps.extend({",
        1,
    )
    image_branch = (
        '  z.object({ id: z.string().min(1), type: z.literal("image"), '
        "props: ELEMENT_PROP_SCHEMAS.image.loose() }),"
    )
    key = component["key"]
    staged_branch = (
        f'  z.object({{ id: z.string().min(1), type: z.literal("{key}"), '
        f"props: ELEMENT_PROP_SCHEMAS.{key}.loose() }}),"
    )
    schema_source = schema_source.replace(image_branch, image_branch + "\n" + staged_branch, 1)
    (sandbox_dsl / "src" / "schema.ts").write_text(schema_source, encoding="utf-8")

    # 组件实现落位（相对 import "../registry" 在沙箱里解析）。
    (
        sandbox_anim / "src" / "components" / f"{component_class_name(component['key'])}.tsx"
    ).write_text(component["component_tsx"].strip() + "\n", encoding="utf-8")

    tsc = sandbox_anim / "node_modules" / ".bin" / "tsc"
    command = (
        [str(tsc), "--noEmit", "-p", str(sandbox_anim)]
        if tsc.exists()
        else ["pnpm", "exec", "tsc", "--noEmit"]
    )
    return _run_status(command)


def _link_node_modules(
    source: Path,
    target: Path,
    *,
    overrides: dict[str, Path] | None = None,
    skip: set[str] | None = None,
) -> None:
    """把包的 node_modules 结构镜像成沙箱内的符号链接（target 必须是真实目录）。

    整目录 symlink 的话覆盖其中的子条目会动到真实仓库的文件，这里逐条目链接；
    skip 的条目不镜像（由调用方用覆盖 / 单独调用处理）。source 不存在（CI 只装了
    Python 依赖、workspace 未安装）时直接跳过：没有内容可链接，链接步本身是 no-op。
    """
    if not source.exists():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    target.mkdir(exist_ok=True)
    overrides = overrides or {}
    skip = skip or set()
    for entry in source.iterdir():
        if entry.name in skip or entry.name in overrides:
            continue
        link = target / entry.name
        if not link.exists():
            # 绝对目标：相对路径在 macOS 的 /tmp → /private/var 这类目录差异下会
            # 算错层数（relpath 不解析符号链接），链出来的 .bin 是死链。沙箱与克隆
            # 都是本机临时目录，绝对目标没有跨机器问题。
            os.symlink(entry.resolve(), link)
    # overrides 与 source 内容无关（比如空目录里的 @videomaker/scene-dsl）：单独成环。
    for name, dest in overrides.items():
        link = target / name
        if not link.exists():
            os.symlink(dest.resolve(), link)


def _sandbox_python_check(component: dict, staging: Path) -> tuple[bool, str]:
    """沙箱 scene.py（登记点插入生成 props 后）做 ast.parse：语法错误在 staging 就回传。"""
    key = component["key"]
    staging.mkdir(parents=True, exist_ok=True)
    sandbox_scene = staging / "scene.py"
    source = _repo_path("apps", "api", "app", "schemas", "scene.py").read_text(encoding="utf-8")
    source = source.replace(
        "class FeatureMapFocus(_Base):",
        component["python_props"].strip() + "\n\n\nclass FeatureMapFocus(_Base):",
        1,
    )
    source = source.replace(
        '    "feature_map": FeatureMapProps,',
        f'    "feature_map": FeatureMapProps,\n    "{key}": {component_class_name(key)}Props,',
        1,
    )
    sandbox_scene.write_text(source, encoding="utf-8")
    ok, output = _run_status(
        [
            "uv",
            "run",
            "python",
            "-c",
            f"import ast; ast.parse(open({str(sandbox_scene)!r}, encoding='utf-8').read())",
        ],
        cwd=_repo_path("apps", "api"),
    )
    return ok, output


# ---------------------------------------------------------------------------
# apply（显式应用通道）：写进工作区 → 契约检查 + 工作区编译，失败回滚
# ---------------------------------------------------------------------------


def apply_and_audit(component: dict) -> tuple[bool, list[str], str]:
    """显式应用组件到工作区并跑门禁；失败时回滚全部半成品登记。

    返回 (passed, steps, audit_output)。这是 import 路由（用户显式应用 / 分享包导入）
    的入口——生成通道（stage_generated_component）不经过这里。
    """
    # 工作区快照 → 写入 → 回滚必须整体串行：两个并发 apply 会互相覆盖对方的快照，
    # 回滚时把对方已写入的登记也抹掉。
    with _apply_lock:
        return _apply_and_audit_locked(component)


_apply_lock = threading.Lock()


def _apply_and_audit_locked(component: dict) -> tuple[bool, list[str], str]:
    key = component["key"]
    class_name = component_class_name(key)
    component_file = _repo_path("packages", "animation", "src", "components", f"{class_name}.tsx")
    existed = component_file.exists()
    snapshots: dict[str, str] = {}
    for rel in _APPLY_FILES:
        path = _repo_path(rel)
        if path.exists():
            snapshots[rel] = path.read_text(encoding="utf-8")
    component_snapshot = component_file.read_text(encoding="utf-8") if existed else None
    try:
        steps = apply_generated_component(component)
        passed, audit = audit_component(key)
        if passed:
            checks_ok, checks_report = _workspace_checks()
            if not checks_ok:
                passed = False
                audit = (audit + "\n" + checks_report).strip()
        if not passed:
            _restore(snapshots, component_file, component_snapshot)
        return passed, steps, audit
    except BaseException:
        _restore(snapshots, component_file, component_snapshot)
        raise


def _restore(
    snapshots: dict[str, str], component_file: Path, component_snapshot: str | None
) -> None:
    """把工作区登记点恢复到 apply 前：改过的写回原内容，新增的文件删除。

    组件实现文件不在 _APPLY_FILES 里（每次的文件名随组件变）：应用前存在就写回原内容，
    不存在（本次新增）才删除。
    """
    for rel, content in snapshots.items():
        path = _repo_path(rel)
        if path.exists():
            path.write_text(content, encoding="utf-8")
    if component_snapshot is None:
        if component_file.exists():
            component_file.unlink()
    else:
        component_file.write_text(component_snapshot, encoding="utf-8")


def _workspace_checks() -> tuple[bool, str]:
    """工作区级编译检查：两个 TS 包的 tsc 与 API 的 import 冒烟（契约检查之外的第二道）。"""
    problems: list[str] = []
    ok = True
    for package in ("packages/animation", "packages/scene-dsl"):
        tsc = _repo_path(package, "node_modules", ".bin", "tsc")
        command = [str(tsc), "--noEmit"] if tsc.exists() else ["pnpm", "exec", "tsc", "--noEmit"]
        check_ok, output = _run_status(command, cwd=_repo_path(package))
        if not check_ok:
            ok = False
            problems.append(f"{package} tsc 失败：\n{output}")
    import_ok, import_output = _run_status(
        ["uv", "run", "python", "-c", "import app.schemas.scene, app.services.catalog"],
        cwd=_repo_path("apps", "api"),
    )
    if not import_ok:
        ok = False
        problems.append(f"scene.py / catalog.py 导入失败：\n{import_output}")
    return ok, "\n\n".join(problems)


def extract_component_package(key: str) -> dict:
    """从仓库提取一个已登记组件的分享包（PRD 第四阶段：组件分享给其他用户复用）。

    四个登记片段用锚点正则抽取：TSX 实现全文、schema 的 props 块、Python 的 props 类、
    目录条目（label / desc 从目录条目解析）。组件未登记时抛 HarvestError。
    """
    class_name = component_class_name(key)
    # 实现文件从 builtins 的 import 解析：组件不一定一文件一类
    # （BarChart / Matrix 都合并放在 DataViz.tsx）。
    builtins = _repo_path("packages", "animation", "src", "builtins.ts").read_text(encoding="utf-8")
    import_match = re.search(
        # 组件文件名允许数字（Conv2d.tsx / Svg2dPlot.tsx），不能只认字母。
        rf'import \{{ [^}}]*\b{class_name}\b[^}}]*\}} from "(\./components/[A-Za-z][A-Za-z0-9]*)"',
        builtins,
    )
    if not import_match:
        raise HarvestError(f"builtins.ts 里找不到 {key} 的实现 import")
    tsx = _repo_path("packages", "animation", "src", import_match.group(1) + ".tsx")
    if not tsx.exists():
        raise HarvestError(f"组件 {key} 的实现文件不存在：{import_match.group(1)}.tsx")

    schema_ts = _repo_path("packages", "scene-dsl", "src", "schema.ts").read_text(encoding="utf-8")
    props_pattern = r"^  " + re.escape(key) + r": baseProps\.extend\(\{\n(.*?\n)  \}\),$\n?"
    props_match = re.search(props_pattern, schema_ts, re.MULTILINE | re.DOTALL)
    if not props_match:
        raise HarvestError(f"schema.ts 里没有 {key} 的 props 块")
    props_ts = "  " + key + ": baseProps.extend({\n" + props_match.group(1) + "  }),"

    python_src = _repo_path("apps", "api", "app", "schemas", "scene.py").read_text(encoding="utf-8")
    class_pattern = r"^class " + class_name + r"Props\(BoxProps\):\n(.*?)(?=\n\nclass |\n\ndef )"
    class_match = re.search(class_pattern, python_src, re.MULTILINE | re.DOTALL)
    if not class_match:
        raise HarvestError(f"scene.py 里没有 {class_name}Props 类")
    python_props = ("class " + class_name + "Props(BoxProps):\n" + class_match.group(1)).rstrip()

    catalog_src = _repo_path("apps", "api", "app", "services", "catalog.py").read_text(
        encoding="utf-8"
    )
    catalog_pattern = r'^    "' + re.escape(key) + r'": \{\n(.*?\n)    \},$'
    catalog_match = re.search(catalog_pattern, catalog_src, re.MULTILINE | re.DOTALL)
    if not catalog_match:
        raise HarvestError(f"catalog.py 里没有 {key} 的目录条目")
    label_match = re.search(r'"desc": "([^"]+)', catalog_match.group(1))
    desc = label_match.group(1) if label_match else key
    label = desc.split("：")[0][:20]
    catalog_props_match = re.search(r'"props": "([^"]+)"', catalog_match.group(1))
    catalog_props = catalog_props_match.group(1) if catalog_props_match else "TODO"

    return {
        "key": key,
        "label": label,
        "desc": desc,
        "props_ts": props_ts,
        "python_props": python_props,
        "component_tsx": tsx.read_text(encoding="utf-8").rstrip() + "\n",
        "catalog_props": catalog_props,
    }


def audit_component(key: str) -> tuple[bool, str]:
    """契约检查：登记链完整返回 (True, 输出)；失败返回 (False, FAIL 清单)。"""
    output = _run(["node", "scripts/component-registry.mjs", key], cwd=_repo_path())
    return ("FAIL" not in output), output.strip()
