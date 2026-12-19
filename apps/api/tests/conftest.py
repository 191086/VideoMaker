"""pytest 公共配置：分层标记，以及 integration / e2e 共用的测试基础设施。

测试按目录分三层，标记由本文件按目录自动打上，
可用 ``-m unit`` / ``-m integration`` / ``-m e2e`` 单独运行：

- ``tests/unit/``：纯逻辑，无 I/O。Scene DSL 校验、布局、字幕切分、导演回路
  （LLM 与静帧渲染均为假实现）。
- ``tests/integration/``：单个 HTTP 路由 → 服务层 → PostgreSQL 测试库，
  验证校验、状态流转与持久化；LLM 固定为 Mock。
- ``tests/e2e/``：创作主流程端到端，建项目 → 策划 → 脚本 → 分镜 → AI 优化，
  Mock LLM + 测试库。

integration / e2e 需要本地 PostgreSQL（``scripts/services.sh start``），不可达时自动跳过。
测试库与开发库在同一服务器，但库名固定为 ``videomaker_test``，每次会话重建，不会触碰开发数据。
真实 LLM / edge-tts / Remotion 导出的全链路由 ``uv run python -m scripts.acceptance`` 做人工验收。
"""

import os

# 必须先于任何 app 导入：Settings 与 app.db.session 在导入时读取并缓存配置，
# 而环境变量优先级高于 .env。
os.environ["LLM_PROVIDER"] = "mock"

from collections.abc import AsyncIterator, Iterator  # noqa: E402

import pytest  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import create_engine, make_url, text  # noqa: E402
from sqlalchemy.exc import OperationalError  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine  # noqa: E402

import app.models  # noqa: E402, F401 - 把全部 ORM 模型注册到 Base.metadata，供建表使用
from app.api.deps import get_db  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.db.base import Base  # noqa: E402

LAYERS = ("unit", "integration", "e2e")
TEST_DATABASE = "videomaker_test"
PROJECT_PAYLOAD = {"name": "梯度下降 60 秒", "topic": "梯度下降", "audience": "算法工程师"}


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """按测试所在目录自动打分层标记，免去每个文件重复声明。"""
    for item in items:
        layer = item.path.parent.name
        if layer in LAYERS:
            item.add_marker(pytest.mark.__getattr__(layer))


# ---------------------------------------------------------------------------
# 测试数据库
# ---------------------------------------------------------------------------


def _admin_engine(url):
    """连到维护库 postgres 的自动提交连接，用于建 / 删测试库。"""
    return create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")


@pytest.fixture(scope="session")
def database_url() -> Iterator[str]:
    """会话开始时重建一个空的测试库，结束后删除；PostgreSQL 不可达时跳过依赖它的测试。

    默认复用开发库连接串的主机与凭据，只把库名换成 videomaker_test；可用 TEST_DATABASE_URL 覆盖。
    """
    settings_url = make_url(get_settings().database_url)
    url = make_url(os.environ.get("TEST_DATABASE_URL") or settings_url.set(database=TEST_DATABASE))
    if not url.database or url.database == settings_url.database:
        pytest.fail(f"测试库不能与开发库相同：{url.database}")

    admin = _admin_engine(url)
    try:
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)'))
            connection.execute(text(f'CREATE DATABASE "{url.database}"'))
    except OperationalError as error:
        pytest.skip(f"PostgreSQL 不可达，跳过 integration / e2e 测试：{error.orig}")
    finally:
        admin.dispose()

    try:
        yield url.render_as_string(hide_password=False)
    finally:
        admin = _admin_engine(url)
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture(scope="session")
async def engine(database_url: str) -> AsyncIterator[AsyncEngine]:
    """测试库引擎。

    表结构直接由 Base.metadata 建出；迁移本身由 `pnpm --filter @videomaker/api check` 冒烟。
    """
    engine = create_async_engine(database_url)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest.fixture
async def db(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    """每个测试独占一个连接事务，结束后整体回滚，测试之间互不污染。

    服务层里的 commit 在此模式下只释放保存点，数据不会真正落到测试库。
    """
    async with engine.connect() as connection:
        transaction = await connection.begin()
        session = AsyncSession(
            bind=connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
        )
        try:
            yield session
        finally:
            await session.close()
            if transaction.is_active:
                await transaction.rollback()


# ---------------------------------------------------------------------------
# HTTP 客户端与常用数据
# ---------------------------------------------------------------------------


@pytest.fixture
async def client(db: AsyncSession) -> AsyncIterator[AsyncClient]:
    """经过完整 ASGI 栈（路由、参数校验、异常处理）的 HTTP 客户端，数据库指向测试事务。"""
    from app.main import app

    async def override_get_db() -> AsyncIterator[AsyncSession]:
        yield db

    app.dependency_overrides[get_db] = override_get_db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            yield client
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.fixture
async def project(client: AsyncClient) -> dict:
    """已创建的空项目。"""
    response = await client.post("/api/projects", json=PROJECT_PAYLOAD)
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture
async def storyboarded_project(client: AsyncClient, project: dict) -> dict:
    """已生成脚本与分镜场景的项目详情（Mock 导演：6 个分镜，每个场景版本为 1）。"""
    for step in ("script", "storyboard"):
        response = await client.post(f"/api/projects/{project['id']}/{step}")
        assert response.status_code == 200, response.text
    return response.json()
