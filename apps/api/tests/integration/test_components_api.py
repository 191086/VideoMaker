"""自定义组件生成（PRD 第四阶段）的编排：生成 → 应用 → 门禁 → 失败反馈循环。

编排测试不碰真实仓库：scaffold 应用与契约检查被替换成假实现（只验证编排逻辑与
反馈循环）；真实全链（真实 LLM 生成 + scaffold 落库 + 门禁）由人工验收覆盖。
"""

import pytest
from httpx import AsyncClient


@pytest.fixture
def fake_harvest(monkeypatch):
    from app.services import harvest as harvest_service

    calls: dict = {"applied": [], "audit_results": []}

    def fake_apply(component):
        calls["applied"].append(component["key"])
        return [f"scaffold: {component['key']}", "schema.ts: props 写入", "实现写入"]

    def fake_audit(key):
        return calls["audit_results"].pop(0)

    monkeypatch.setattr(harvest_service, "apply_generated_component", fake_apply)
    monkeypatch.setattr(harvest_service, "audit_component", fake_audit)
    return calls


async def test_generate_component_applies_and_passes_gate(
    client: AsyncClient, fake_harvest
) -> None:
    fake_harvest["audit_results"] = [(True, "component registry audit passed: 1/1")]
    response = await client.post(
        "/api/components/generate", json={"instruction": "一个注意力权重条形图"}
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["audit_pass"] is True
    assert body["key"] == "attention_bars"
    assert body["attempts"] == 1
    assert len(fake_harvest["applied"]) == 1


async def test_gate_failure_feeds_audit_back_for_retry(
    client: AsyncClient, fake_harvest, monkeypatch
) -> None:
    """第一次门禁失败：FAIL 清单作为修复指令回传，第二次通过。"""
    fake_harvest["audit_results"] = [
        (False, "FAIL scene.ts: props 缺失"),
        (True, "component registry audit passed: 1/1"),
    ]
    seen_instructions: list[str] = []

    from app.services.director import Director

    async def capture_generate(self, *, instruction, existing):
        seen_instructions.append(instruction)
        return {
            "key": "attention_bars",
            "label": "注意力权重条",
            "desc": "d",
            "props_ts": "props",
            "python_props": "props",
            "component_tsx": "tsx",
            "catalog_props": "p",
        }

    monkeypatch.setattr(Director, "generate_component", capture_generate)
    response = await client.post(
        "/api/components/generate", json={"instruction": "一个注意力权重条形图"}
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["audit_pass"] is True
    assert body["attempts"] == 2
    # 第二次的生成指令带上了第一次的 FAIL 清单。
    assert "props 缺失" in seen_instructions[1]
    assert len(fake_harvest["applied"]) == 2


async def test_generate_component_requires_instruction(client: AsyncClient) -> None:
    response = await client.post("/api/components/generate", json={"instruction": ""})
    assert response.status_code == 422


async def test_component_share_roundtrip(client: AsyncClient, fake_harvest) -> None:
    """组件分享（PRD 第四阶段）：从仓库提取已登记组件 → 导入走同一 apply 路径。"""

    exported = await client.get("/api/components/feature_map/share")
    assert exported.status_code == 200, exported.text
    package = exported.json()
    assert package["key"] == "feature_map"
    # feature_map 的实现合并放在 DataViz.tsx（含其它组件）：全文导出但断言关键内容即可。
    assert "ElementComponent" in package["component_tsx"]
    assert "FeatureMapProps" in package["python_props"]
    assert "values" in package["props_ts"]

    # 已存在同名组件时拒绝导入（防止覆盖已登记资产）。
    conflict = await client.post("/api/components/import", json=package)
    assert conflict.status_code == 409

    # 导入成功路径：改 key 绕开同名冲突（走 apply 的 fake：记录写入的 key）。
    package = {**package, "key": "shared_feature_map"}
    fake_harvest["audit_results"] = [(True, "component registry audit passed: 1/1")]

    def fake_apply(component):
        fake_harvest["applied"].append(component["key"])
        return ["scaffold", "写入"]

    import_response = await client.post("/api/components/import", json=package)
    assert import_response.status_code == 200, import_response.text
    assert import_response.json()["audit_pass"] is True
    assert fake_harvest["applied"] == ["shared_feature_map"]


async def test_component_share_unknown_key_returns_404(client: AsyncClient) -> None:
    response = await client.get("/api/components/does_not_exist/share")
    assert response.status_code == 404
    assert "没有实现文件" in response.json()["detail"] or "builtins" in response.json()["detail"]
