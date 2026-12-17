from fastapi import APIRouter, Depends
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.session import get_db

router = APIRouter(tags=["health"])


async def _check_database(db: AsyncSession) -> str:
    try:
        await db.execute(text("SELECT 1"))
        return "ok"
    except Exception as exc:  # noqa: BLE001 - 健康检查需要把任何异常转成可读状态
        return f"error: {exc.__class__.__name__}"


async def _check_redis() -> str:
    settings = get_settings()
    try:
        client = Redis.from_url(settings.redis_url, socket_connect_timeout=2)
        await client.ping()
        await client.aclose()
        return "ok"
    except Exception as exc:  # noqa: BLE001
        return f"error: {exc.__class__.__name__}"


@router.get("/health")
async def health(db: AsyncSession = Depends(get_db)) -> dict:
    checks = {
        "database": await _check_database(db),
        "redis": await _check_redis(),
    }
    healthy = all(status == "ok" for status in checks.values())
    return {"status": "ok" if healthy else "degraded", "checks": checks}
