from httpx import AsyncClient


async def test_health_reports_database_and_redis(client: AsyncClient) -> None:
    response = await client.get("/api/health")

    assert response.status_code == 200
    body = response.json()
    assert set(body["checks"]) == {"database", "redis"}
    # 数据库走测试库必然可用；Redis 不是后端测试的前置条件，缺了只应降级而不是报错
    assert body["checks"]["database"] == "ok"
    assert body["status"] == ("ok" if body["checks"]["redis"] == "ok" else "degraded")
