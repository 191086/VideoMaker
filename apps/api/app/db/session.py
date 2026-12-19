from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import get_settings

_settings = get_settings()

# API 侧使用 async engine；Celery worker 中的同步任务后续按需另建 sync engine。
engine = create_async_engine(_settings.database_url, pool_pre_ping=True)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)

# API 侧的会话依赖统一走 app.api.deps.get_db，便于测试用 dependency_overrides 整体替换。
