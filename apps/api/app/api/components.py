"""自定义组件生成路由（PRD 第四阶段）：自然语言 → LLM 生成登记代码 → 应用到工作区。

生成的组件落在工作区（未提交的 git 变更）：人工评审通过后才提交——PRD 要求
「不在浏览器或渲染进程中执行未经评审的代码」，构建期注册 + 人工评审保证。
契约检查失败的问题清单直接返回给调用方（前端把它喂回「修复指令」再生成）。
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


@router.post("/import")
async def import_component(package: dict):
    """导入组件分享包：应用到工作区（未提交）并跑契约检查；失败返回问题清单。"""
    key = str(package.get("key") or "")
    if not re.fullmatch(r"[a-z][a-z0-9_]{1,40}", key):
        raise HTTPException(status_code=400, detail=f"组件 key 不合法：{key!r}")
    missing = [
        f
        for f in ("props_ts", "python_props", "component_tsx", "catalog_props")
        if not str(package.get(f) or "").strip()
    ]
    if missing:
        raise HTTPException(status_code=400, detail=f"分享包缺少字段：{', '.join(missing)}")
    if key in list(ELEMENT_TYPES):
        raise HTTPException(status_code=409, detail=f"组件 {key} 已存在（分享前请先移除同名组件）")

    applied = harvest_service.apply_generated_component(package)
    passed, audit = harvest_service.audit_component(key)
    return {
        "key": key,
        "steps": applied,
        "audit_pass": passed,
        "audit": audit,
    }


@router.post("/generate")
async def generate_component(payload: ComponentGenerateRequest):
    """按自然语言描述生成动画组件：LLM 生成登记代码 → 应用到工作区 → 契约检查。

    契约检查失败时把 FAIL 清单作为修复指令回传 LLM（次数上限内）；仍失败则返回
    audit_pass=False 与问题清单，供人工查看工作区里的生成代码。
    """
    existing = list(ELEMENT_TYPES)
    instruction = payload.instruction.strip()
    feedback = ""
    applied: list[str] = []
    audit = ""
    for attempt in range(MAX_ATTEMPTS):
        director = Director(get_llm())
        component = await director.generate_component(
            instruction=f"{instruction}\n\n上一次尝试的契约检查问题（务必全部修复）：\n{feedback}"
            if feedback
            else instruction,
            existing=existing,
        )
        if component["key"] in existing:
            feedback = f"组件 key {component['key']} 与现有元素重名，换一个名字。"
            continue
        applied = harvest_service.apply_generated_component(component)
        passed, audit = harvest_service.audit_component(component["key"])
        if passed:
            return {
                "key": component["key"],
                "label": component["label"],
                "steps": applied,
                "audit_pass": True,
                "attempts": attempt + 1,
            }
        feedback = audit

    return {
        "key": component["key"],
        "label": component["label"],
        "steps": applied,
        "audit_pass": False,
        "audit": audit,
        "attempts": MAX_ATTEMPTS,
    }
