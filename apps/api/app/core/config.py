from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# apps/api/app/core/config.py → parents[4] 为仓库根目录
_REPO_ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    """运行时配置。优先读取环境变量，其次读取 apps/api/.env。"""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "VideoMaker API"
    debug: bool = False

    cors_origins: list[str] = ["http://localhost:3000"]

    database_url: str = "postgresql+psycopg://@localhost:5432/videomaker"
    redis_url: str = "redis://localhost:6379/0"

    minio_endpoint: str = "localhost:9000"
    minio_access_key: str = "minioadmin"
    minio_secret_key: str = "minioadmin"
    minio_bucket: str = "videomaker"
    minio_secure: bool = False

    # LLM（OpenAI 兼容接口）。provider=auto 时：有 api_key 走真实接口，否则使用 mock 导演。
    llm_provider: str = "auto"  # auto | mock | openai_compatible
    llm_api_key: str = ""
    llm_base_url: str = "https://open.bigmodel.cn/api/paas/v4"
    llm_model: str = "glm-5.3-flash"
    llm_timeout: float = 240.0
    # LLM 并发调用上限（生成分镜场景等并发路径共用）：1 = 串行，配合流式响应最稳。
    llm_concurrency: int = 1
    llm_max_retries: int = 2
    llm_max_repair_attempts: int = 3
    # 评审静帧用的多模态模型；为空时沿用 llm_model。
    llm_vision_model: str = ""

    # 视觉自检回路（AI 优化这一镜）：渲染静帧 → 评审 → 修改 → 复评。
    refine_max_rounds: int = 2
    refine_score_threshold: int = 90
    refine_still_scale: float = 0.5

    # TTS（edge-tts）。tts_timeout 是单镜合成的上限（秒）：edge-tts 是异步流但可能
    # 挂死，超时按 TTSError 处理（长任务里中止任务，单镜配音返回 502）。
    tts_voice: str = "zh-CN-XiaoxiaoNeural"
    tts_timeout: float = 60.0

    # 渲染
    render_app_dir: str = str(_REPO_ROOT / "apps" / "render")
    # 封面标题叠加用的中文字体（留空自动探测常见路径）。
    cover_font_path: str = ""
    renders_dir: str = str(_REPO_ROOT / "renders")
    pnpm_bin: str = "pnpm"
    ffmpeg_bin: str = "ffmpeg"
    ffprobe_bin: str = "ffprobe"
    render_concurrency: int = 4
    # 导出时并行渲染的 Remotion 进程数：每个进程内部还有 render_concurrency 路分片，
    # 并行进程过多会挤爆内存——默认 2 路（六镜导出约省一半时间）。
    render_parallel: int = 2
    render_timeout: int = 1800

    # Manim 模板片段：渲染质量（low 480p / medium 720p / high 1080p）、单次渲染超时（秒）。
    manim_quality: str = "medium"
    manim_timeout: int = 180
    uv_bin: str = "uv"

    @property
    def repo_root(self) -> Path:
        return _REPO_ROOT


@lru_cache
def get_settings() -> Settings:
    return Settings()
