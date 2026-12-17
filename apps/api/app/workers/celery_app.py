from celery import Celery

from app.core.config import get_settings

_settings = get_settings()

# include 由 Celery 在 app 创建后再导入任务模块，避免 celery_app ↔ tasks 的循环导入。
celery_app = Celery(
    "videomaker",
    broker=_settings.redis_url,
    backend=_settings.redis_url,
    include=["app.workers.tasks"],
)
celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="Asia/Shanghai",
    enable_utc=True,
    task_default_queue="videomaker",
)
