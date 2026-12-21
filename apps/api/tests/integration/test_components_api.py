"""自定义组件生成（PRD 第四阶段）的编排：生成 → staging 检查 → 显式应用 → 失败反馈循环。

编排测试不碰真实仓库：staging 检查与 apply 被替换成假实现（只验证编排逻辑、工作区
不被 generate 写入、失败反馈循环与显式应用）；真实全链（真实 LLM 生成 + scaffold 落库
+ 门禁）由人工验收覆盖。
"""

import pytest
from httpx import AsyncClient


@pytest.fixture
def fake_harvest(monkeypatch):
    from app.services import harvest as harvest_service

    calls: dict = {
        "applied": [],  # apply_and_audit 收到的 key（显式应用）
        "staged": [],  # stage_generated_component 收到的 key（生成通道）
        "stage_results": [],
        "apply_results": [],
    }

    def fake_stage(component):
        calls["staged"].append(component["key"])
        passed, report = calls["stage_results"].pop(0)
        return {
            "key": component["key"],
            "class_name": harvest_service.component_class_name(component["key"]),
            "staging": "/tmp/staging",
            "checks": {"ts": passed, "python": passed, "purity": passed},
            "passed": passed,
            "report": report,
        }

    def fake_apply_and_audit(component):
        calls["applied"].append(component["key"])
        return calls["apply_results"].pop(0)

    monkeypatch.setattr(harvest_service, "stage_generated_component", fake_stage)
    monkeypatch.setattr(harvest_service, "apply_and_audit", fake_apply_and_audit)
    return calls


def _component(key: str = "attention_bars") -> dict:
    return {
        "key": key,
        "label": "注意力权重条",
        "desc": "d",
        "props_ts": "props",
        "python_props": "props",
        "component_tsx": "tsx",
        "catalog_props": "p",
    }


async def test_generate_stages_and_passes_gate(client: AsyncClient, fake_harvest) -> None:
    """generate 只落 staging（不写工作区），通过时返回可显式应用的分享包。"""
    fake_harvest["stage_results"] = [(True, "")]
    response = await client.post(
        "/api/components/generate", json={"instruction": "一个注意力权重条形图"}
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["audit_pass"] is True
    assert body["key"] == "attention_bars"
    assert body["attempts"] == 1
    assert body["package"]["key"] == "attention_bars"
    assert fake_harvest["staged"] == ["attention_bars"]
    assert fake_harvest["applied"] == [], "generate 不进工作区，应用必须走显式 import"


async def test_gate_failure_feeds_report_back_for_retry(
    client: AsyncClient, fake_harvest, monkeypatch
) -> None:
    """第一次 staging 检查失败：问题清单作为修复指令回传，第二次通过。"""
    fake_harvest["stage_results"] = [
        (False, "TypeScript 编译失败：tokens.color.success 不存在"),
        (True, ""),
    ]
    seen_instructions: list[str] = []

    from app.services.director import Director

    async def capture_generate(self, *, instruction, existing):
        seen_instructions.append(instruction)
        return _component()

    monkeypatch.setattr(Director, "generate_component", capture_generate)
    response = await client.post(
        "/api/components/generate", json={"instruction": "一个注意力权重条形图"}
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["audit_pass"] is True
    assert body["attempts"] == 2
    # 第二次的生成指令带上了第一次的问题清单。
    assert "tokens.color.success 不存在" in seen_instructions[1]
    assert fake_harvest["staged"] == ["attention_bars", "attention_bars"]


async def test_generate_gives_up_after_max_attempts(client: AsyncClient, fake_harvest) -> None:
    fake_harvest["stage_results"] = [(False, "问题 A")] * 5
    response = await client.post(
        "/api/components/generate", json={"instruction": "一个注意力权重条形图"}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["audit_pass"] is False
    assert body["attempts"] == 3
    assert "问题 A" in body["audit"]
    assert "package" not in body


async def test_generate_component_requires_instruction(client: AsyncClient) -> None:
    response = await client.post("/api/components/generate", json={"instruction": ""})
    assert response.status_code == 422


async def test_component_share_roundtrip(client: AsyncClient, fake_harvest) -> None:
    """组件分享（PRD 第四阶段）：从仓库提取已登记组件 → 导入走显式 apply 路径。"""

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

    # 导入成功路径：改 key 绕开同名冲突（走 apply_and_audit 的 fake：记录写入的 key）。
    package = {**package, "key": "shared_feature_map"}
    fake_harvest["apply_results"] = [
        (True, ["scaffold", "写入"], "component registry audit passed: 1/1")
    ]

    import_response = await client.post("/api/components/import", json=package)
    assert import_response.status_code == 200, import_response.text
    assert import_response.json()["audit_pass"] is True
    assert fake_harvest["applied"] == ["shared_feature_map"]


async def test_import_rejects_wrong_field_types(client: AsyncClient) -> None:
    """分享包字段的类型校验：props_ts 等必须是字符串（非字符串 400）。"""
    base = _component("typed_component")
    response = await client.post(
        "/api/components/import", json={**base, "props_ts": {"not": "a string"}}
    )
    assert response.status_code == 400
    assert "必须是字符串" in response.json()["detail"]

    response = await client.post("/api/components/import", json={**base, "python_props": 123})
    assert response.status_code == 400


async def test_component_share_unknown_key_returns_404(client: AsyncClient) -> None:
    response = await client.get("/api/components/does_not_exist/share")
    assert response.status_code == 404
    assert "没有实现文件" in response.json()["detail"] or "builtins" in response.json()["detail"]
