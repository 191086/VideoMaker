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
