"""自定义组件生成路由（PRD 第四阶段）：自然语言 → LLM 生成登记代码 → staging 检查 → 显式应用。

生成的组件先落 staging（仓库 .harvest/，git 忽略）：staging 里只编译与做静态检查，
不进工作区、不渲染——dev server 不会热加载任何生成代码（PRD 硬约束：不在浏览器或
渲染进程中执行未经评审的代码）。用户看到生成结果后走 /import 显式应用到工作区
（未提交的 git 变更），契约检查失败回滚半成品；人工评审通过后随仓库提交。
"""

from __future__ import annotations

import re

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.schemas.scene import ELEMENT_TYPES
from app.services import harvest as harvest_service
from app.services.director import Director
from app.services.llm import get_llm

router = APIRouter(prefix="/api/components", tags=["components"])

MAX_ATTEMPTS = 3

# 分享包片段的长度上限：TSX 实现与 props 定义都是小文件，超大的直接拒绝。
_FIELD_MAX_LENGTH = 200_000


class ComponentGenerateRequest(BaseModel):
    instruction: str = Field(min_length=4, max_length=2000)


@router.get("/{key}/share")
async def share_component(key: str):
    """导出组件分享包：四个登记片段（TSX 实现、两侧 props、目录说明）。

    导入方走同一份 apply 路径落库，再跑契约检查——与生成共用一条收获管线。
    """
    try:
        package = harvest_service.extract_component_package(key)
    except harvest_service.HarvestError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    return package


def _validate_package_fields(package: dict, key: str) -> None:
    """分享包字段的类型与长度校验（字段缺失 / 非字符串 / 超长都 400）。"""
    if not isinstance(package, dict):
        raise HTTPException(status_code=400, detail="分享包必须是 JSON 对象")
    missing = []
    wrong_type = []
    for field in ("props_ts", "python_props", "component_tsx", "catalog_props"):
        value = package.get(field)
        if value is None or (isinstance(value, str) and not value.strip()):
            missing.append(field)
        elif not isinstance(value, str):
            wrong_type.append(field)
        elif len(value) > _FIELD_MAX_LENGTH:
            raise HTTPException(status_code=400, detail=f"分享包字段超长：{field}")
    if missing:
        raise HTTPException(status_code=400, detail=f"分享包缺少字段：{', '.join(missing)}")
    if wrong_type:
        raise HTTPException(
            status_code=400, detail=f"分享包字段必须是字符串：{', '.join(wrong_type)}"
        )
    if not re.fullmatch(r"[a-z][a-z0-9_]{1,40}", key):
        raise HTTPException(status_code=400, detail=f"组件 key 不合法：{key!r}")


@router.post("/import")
async def import_component(package: dict):
    """显式应用组件分享包：写到工作区（未提交）→ 契约检查 + 工作区编译。

    任何检查失败都会回滚半成品登记（工作区回到应用前），并把问题清单返回给调用方。
    """
    key = str(package.get("key") or "")
    _validate_package_fields(package, key)
    if key in list(ELEMENT_TYPES):
        raise HTTPException(status_code=409, detail=f"组件 {key} 已存在（分享前请先移除同名组件）")

    passed, applied, audit = harvest_service.apply_and_audit(package)
    return {
        "key": key,
        "steps": applied,
        "audit_pass": passed,
        "audit": audit,
    }


@router.post("/generate")
async def generate_component(payload: ComponentGenerateRequest):
    """按自然语言描述生成动画组件：LLM 生成登记代码 → 落 staging → 沙箱检查。

    staging 检查（TypeScript 编译 / Python 语法 / 导出与纯度）失败时把问题清单作为
    修复指令回传 LLM（次数上限内）。通过时返回分享包（package），由用户显式调用
    /import 应用到工作区；工作区在 generate 里不会被写入。
    """
    existing = list(ELEMENT_TYPES)
    instruction = payload.instruction.strip()
    feedback = ""
    report = ""
    component: dict = {}
    for attempt in range(MAX_ATTEMPTS):
        director = Director(get_llm())
        component = await director.generate_component(
            instruction=f"{instruction}\n\n上一次尝试的问题（务必全部修复）：\n{feedback}"
            if feedback
            else instruction,
            existing=existing,
        )
        if component["key"] in existing:
            feedback = f"组件 key {component['key']} 与现有元素重名，换一个名字。"
            continue
        staged = harvest_service.stage_generated_component(component)
        if staged["passed"]:
            return {
                "key": component["key"],
                "label": component["label"],
                "audit_pass": True,
                "audit": staged["report"] or "staging 检查全部通过（TypeScript / Python / 纯度）",
                "checks": staged["checks"],
                "package": component,
                "attempts": attempt + 1,
            }
        report = staged["report"]
        feedback = report

    return {
        "key": component.get("key", ""),
        "label": component.get("label", ""),
        "audit_pass": False,
        "audit": report,
        "attempts": MAX_ATTEMPTS,
    }
