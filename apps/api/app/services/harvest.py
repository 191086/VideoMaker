"""收获管线（PRD §5.4 / 第四阶段）：把 LLM 生成的组件代码应用到仓库并跑门禁。

流程（PRD 的约束是硬性的——生成的组件是仓库代码、构建期注册，不在运行时执行未评审代码）：
1. 导演按 COMPONENT_SYSTEM 生成登记代码（key / props / TSX 实现 / Python 模型 / 目录说明）；
2. 本模块应用它：先跑 scaffold（全部登记点的骨架，幂等），再把 LLM 的实现写进骨架
   （props 定义替换 TODO、组件实现覆盖占位、目录条目替换占位说明）；
3. 跑契约检查（component-registry audit）——失败把清单返回给调用方反馈给 LLM 修复（重试
   上限内），或转人工。

应用只发生在工作区（未提交的 git 变更）：人工评审的对象是资产，评审通过后才提交——
「不在浏览器或渲染进程中执行未经评审的代码」由构建期注册保证。
"""

from __future__ import annotations

import re
import subprocess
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


def _repo_path(*parts: str) -> Path:
    return get_settings().repo_root.joinpath(*parts)


def apply_generated_component(component: dict) -> list[str]:
    """把 LLM 生成的组件应用到仓库，返回执行的步骤清单。

    scaffold 是幂等的：失败重试时已存在的登记会被跳过，只补缺失的部分。
    抛 HarvestError 表示 scaffold 本身失败（锚点漂移等），需要人工处理。
    """
    key = component["key"]
    label = component.get("label") or key
    desc = component.get("desc") or label
    steps: list[str] = []

    output = _run(
        ["node", "scripts/scaffold-component.mjs", key, f"{label}：{desc}"],
        cwd=_repo_path(),
    )
    steps.append(f"scaffold: {output.strip().splitlines()[-1] if output.strip() else 'done'}")

    # props 定义：替换 schema 两侧的 TODO 占位注释。
    schema_ts = _repo_path("packages", "scene-dsl", "src", "schema.ts")
    source = schema_ts.read_text(encoding="utf-8")
    todo = (
        f"    // TODO：在这里写 props 字段（{label}：{desc}）。"
        "可选字段不要给 zod 默认值（Python 侧写 None 并靠 exclude_none 丢掉）。"
    )
    if todo in source:
        source = source.replace(todo, component["props_ts"].strip(), 1)
        schema_ts.write_text(source, encoding="utf-8")
        steps.append("schema.ts: props 写入")
    elif re.search(
        rf"^{re.escape('  ')}{key}: baseProps\.extend\(\{{\n(?!    // TODO)", source, re.MULTILINE
    ):
        steps.append("schema.ts: props 已存在，跳过")

    python_file = _repo_path("apps", "api", "app", "schemas", "scene.py")
    source = python_file.read_text(encoding="utf-8")
    todo = (
        f'    """{label}：{desc}。'
        'scaffold 占位：在这里写 props 字段（camelCase 别名与 TS 侧一致）。"""'
    )
    if todo in source:
        source = source.replace(todo, component["python_props"].strip(), 1)
        python_file.write_text(source, encoding="utf-8")
        steps.append("scene.py: props 写入")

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
    import json

    return json.dumps(text, ensure_ascii=False)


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
        rf'import \{{ [^}}]*\b{class_name}\b[^}}]*\}} from "(\./components/[A-Za-z]+)"',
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
