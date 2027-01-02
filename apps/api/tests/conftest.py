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
对象存储（MinIO）与 Manim 渲染在所有测试里都换成内存 / 确定性假实现（见 ``isolated_media``）。
真实 LLM / edge-tts / Manim / Remotion 导出的全链路由
``uv run python -m scripts.acceptance`` 做人工验收。
"""

import io
import os
from pathlib import Path
from types import SimpleNamespace

# 必须先于任何 app 导入：Settings 与 app.db.session 在导入时读取并缓存配置，
# 而环境变量优先级高于 .env。
os.environ["LLM_PROVIDER"] = "mock"

from collections.abc import AsyncIterator, Iterator  # noqa: E402

import pytest  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from minio.error import S3Error  # noqa: E402
from sqlalchemy import create_engine, make_url, text  # noqa: E402
from sqlalchemy.exc import OperationalError  # noqa: E402
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncEngine,
    AsyncSession,
    create_async_engine,  # noqa: E402
)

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


class MemoryStorage:
    """内存版对象存储：集成 / e2e 测试不触碰 MinIO，接口与 app.services.storage.Storage 一致。"""

    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, str]] = {}

    def ensure_bucket(self) -> None:
        return None

    def put_bytes(
        self, key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> str:
        self.objects[key] = (data, content_type)
        return key

    def put_file(self, key: str, path, content_type: str = "application/octet-stream") -> str:
        return self.put_bytes(key, Path(path).read_bytes(), content_type)

    def get_bytes(self, key: str) -> bytes:
        if key not in self.objects:
            raise S3Error(None, "NoSuchKey", "The specified key does not exist.", key, "", "")
        return self.objects[key][0]

    def open_stream(self, key: str, *, offset: int = 0, length: int | None = None):
        data = self.get_bytes(key)
        return io.BytesIO(data[offset : None if length is None else offset + length])

    def stat(self, key: str):
        if key not in self.objects:
            raise S3Error(None, "NoSuchKey", "The specified key does not exist.", key, "", "")
        return SimpleNamespace(size=len(self.objects[key][0]))

    def exists(self, key: str) -> bool:
        return key in self.objects

    def delete(self, key: str) -> None:
        self.objects.pop(key, None)

    def copy(self, source: str, target: str) -> str:
        if source not in self.objects:
            raise S3Error(None, "NoSuchKey", "The specified key does not exist.", source, "", "")
        self.objects[target] = self.objects[source]
        return target


# 直接调用 get_storage() 的模块（除定义处 app.services.storage）。漏掉一个，那个模块的测试就会
# 打到真实 MinIO；tests/unit/test_media.py 有守护测试扫描 app/ 下的调用点，新增模块时按提示补进来。
_STORAGE_MODULES = (
    "app.api.media",
    "app.api.render_jobs",
    "app.api.shots",
    "app.main",
    "app.services.assets",
    "app.services.manim",
    "app.services.projects",
    "app.services.render",
    "app.services.share",
    "app.workers.tasks.export",
)

# 常见格式的文件头：测试上传时按后缀取用，让「内容与扩展名相符」的校验走通。
FILE_SIGNATURES = {
    "png": b"\x89PNG\r\n\x1a\n",
    "jpg": b"\xff\xd8\xff\xe0",
    "jpeg": b"\xff\xd8\xff\xe0",
    "webp": b"RIFF\x00\x00\x00\x00WEBP",
    "gif": b"GIF89a",
    "mp4": b"\x00\x00\x00\x18ftypmp42",
    "mov": b"\x00\x00\x00\x14ftypqt  ",
    "m4a": b"\x00\x00\x00\x18ftypM4A ",
    "webm": b"\x1a\x45\xdf\xa3",
    "mp3": b"ID3\x03\x00\x00\x00\x00",
    "wav": b"RIFF\x00\x00\x00\x00WAVE",
    "ogg": b"OggS\x00\x02",
}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
AUDIO_SUFFIXES = {".mp3", ".wav", ".m4a", ".ogg"}


def fake_upload_bytes(filename: str, size: int = 64) -> bytes:
    """拼一段带正确文件头的假文件内容（integration / e2e 上传用）。"""
    suffix = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    head = FILE_SIGNATURES.get(suffix, b"\x00\x00")
    return head[:size].ljust(size, b"\x00")


@pytest.fixture(autouse=True)
def fake_video_qc(monkeypatch):
    """成片质量检测不真跑 FFmpeg 滤镜（blackdetect / silencedetect）：假实现返回
    与 fixture 片段一致的合格结果。真实探测由真实导出的验收覆盖。"""
    from app.services import render as render_service

    def fake_qc(path):
        return render_service.summarize_qc(
            probe={
                "format": {"duration": "8.0"},
                "streams": [
                    {"codec_type": "video", "codec_name": "h264", "width": 1080, "height": 1920},
                    {"codec_type": "audio", "codec_name": "aac"},
                ],
            },
            black_runs=[],
            silence_runs=[],
        )

    monkeypatch.setattr(render_service, "run_video_qc", fake_qc)


@pytest.fixture(autouse=True)
def fake_paper_parse(monkeypatch):
    """论文解析不真跑 Docling（下载布局模型权重 + torch 推理）：假转换器返回已知文本，
    真实的 extract_pdf_file（清洗 / 空文本检查 / 页数）仍被测到。魔数与大小上限由路由
    的流式落盘真校验（不经过这个假实现）。真实解析由人工验收覆盖（真实论文 PDF 上传）。"""
    from types import SimpleNamespace

    from app.services import papers as papers_service

    class FakeConverter:
        def convert(self, path):
            return SimpleNamespace(
                document=SimpleNamespace(
                    export_to_markdown=lambda: (
                        "Gradient Descent: A Survey of First-Order Methods\n\n"
                        "We review gradient descent, momentum and adaptive learning rates."
                    ),
                    pages={1: None, 2: None},
                )
            )

    monkeypatch.setattr(papers_service, "_new_converter", lambda: FakeConverter())


@pytest.fixture(autouse=True)
def fake_audio_pipeline(monkeypatch):
    """配音的外部环节不真跑 FFmpeg / ffprobe：补静默按节拍直接报告加长后的时长，
    探测返回固定时长。两者现在是 async（asyncio 子进程 / wait_for），假实现同样
    awaitable。真实的滤镜链（adelay + apad）、补完后的探测与超时 kill 由人工验收与
    tests/unit/test_tts_subprocess.py（桩二进制）覆盖；时长数学（audio + lead + tail、
    词级时间戳平移）在 synthesize_shot_audio 里，仍然被测试覆盖。
    """
    from app.services import tts as tts_service

    async def fake_apply(path, lead, tail, source_duration):
        if lead <= 0 and tail <= 0:
            return source_duration
        return source_duration + lead + tail

    async def fake_probe(path):
        return 4.2

    monkeypatch.setattr(tts_service, "apply_silence", fake_apply)
    monkeypatch.setattr(tts_service, "probe_duration", fake_probe)


@pytest.fixture(autouse=True)
async def isolated_ai_jobs(monkeypatch):
    """AI 任务的调度循环在测试里默认不可用：会话工厂直接抛错——意外发起的任务会立刻
    暴露，而不是偷偷连到开发库。要真跑调度循环的测试用 job_runner 覆盖会话工厂；
    只验证接口语义的测试用 paused_jobs 阻止 spawn。残留协程在测试结束后取消。"""
    import asyncio

    from app.services import ai_jobs as ai_jobs_service

    def _forbidden():
        raise AssertionError(
            "测试里 AI 任务调度循环使用了默认会话工厂；"
            "用 job_runner（绑定测试事务）或 paused_jobs（不启动）覆盖"
        )

    monkeypatch.setattr(ai_jobs_service, "_open_session", _forbidden)
    yield
    handles = list(ai_jobs_service._handles.values())
    ai_jobs_service._handles.clear()
    for handle in handles:
        if handle.task is not None:
            handle.task.cancel()
    if handles:
        await asyncio.gather(
            *(handle.task for handle in handles if handle.task is not None),
            return_exceptions=True,
        )


@pytest.fixture(autouse=True)
def isolated_media(monkeypatch, tmp_path) -> MemoryStorage:
    """任何测试都不真正运行 Manim / FFmpeg、不触碰 MinIO：对象存储换成内存实现，
    Manim 渲染与素材探测 / 缩略图换成确定性假实现。

    与 LLM_PROVIDER=mock 同一规则——这些是外部环节，由人工验收覆盖。
    假渲染保留真实的 key 计算（clip_key）并把片段写进内存存储，所以「参数没变不重复渲染」
    「导出前安装媒体」这些逻辑仍然被测到；需要验证真实渲染编排的测试
    （tests/unit/test_manim.py、tests/unit/test_assets.py）会把它们换回原实现并伪造子进程。
    """
    import importlib

    from app.core.config import get_settings
    from app.services import assets as assets_service
    from app.services import manim as manim_service
    from app.services import render as render_service

    # 渲染相关的落盘目录也指向临时目录：Remotion 的 public/audio、public/media（渲染前把场景引用的
    # 媒体放进去）与 renders/（评审静帧、配音与导出的临时文件）。否则 e2e 的静帧渲染会把假片段
    # （16 字节的 ftyp 头）写进真实的 apps/render/public/media，之后真实导出拿到同名文件就渲染失败。
    scratch = tmp_path / "render-scratch"
    isolated_settings = get_settings().model_copy(
        update={"render_app_dir": str(scratch / "render"), "renders_dir": str(scratch / "renders")}
    )
    monkeypatch.setattr(render_service, "get_settings", lambda: isolated_settings)

    storage = MemoryStorage()
    for module_name in _STORAGE_MODULES:
        monkeypatch.setattr(importlib.import_module(module_name), "get_storage", lambda: storage)

    def fake_render(name, params, duration, style):
        key = manim_service.clip_key(name, params, duration, style)
        storage.put_bytes(key, b"\x00\x00\x00\x18ftypmp42fake", "video/mp4")
        return manim_service.ManimClip(
            key=key,
            src=f"{manim_service.MEDIA_SCHEME}{key}",
            duration=manim_service._normalize_duration(name, duration),
            width=1280,
            height=720,
        )

    monkeypatch.setattr(manim_service, "render_clip", fake_render)

    def fake_probe(path):
        # 固定的元数据：插入画布时按它定尺寸。图片没有时长，音频没有宽高。
        suffix = path.suffix.lower()
        return assets_service.MediaInfo(
            width=None if suffix in AUDIO_SUFFIXES else 640,
            height=None if suffix in AUDIO_SUFFIXES else 480,
            duration=None if suffix in IMAGE_SUFFIXES else 12.5,
        )

    def fake_thumbnail(path, out_path, *, kind):
        out_path.write_bytes(b"\xff\xd8\xff\xe0fake")
        return True

    monkeypatch.setattr(assets_service, "probe_media", fake_probe)
    monkeypatch.setattr(assets_service, "make_thumbnail", fake_thumbnail)
    return storage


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
async def db_connection(engine: AsyncEngine) -> AsyncIterator[AsyncConnection]:
    """测试事务所在的连接：AI 任务调度循环的会话需要绑定到同一条连接时用它。"""
    async with engine.connect() as connection:
        yield connection


@pytest.fixture
async def db(db_connection: AsyncConnection) -> AsyncIterator[AsyncSession]:
    """每个测试独占一个连接事务，结束后整体回滚，测试之间互不污染。

    服务层里的 commit 在此模式下只释放保存点，数据不会真正落到测试库。
    """
    transaction = await db_connection.begin()
    session = AsyncSession(
        bind=db_connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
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
