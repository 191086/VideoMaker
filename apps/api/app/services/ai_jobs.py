"""长任务机制（走查 #3）：API 进程内的后台任务与各 kind 的 runner。

一套调度框架，每种 kind 注册一个 runner（storyboard / ai_refine；tts 在后续 PR
接入）。任务在调度循环里逐工作单元推进：每个单元完成就落库并更新进度，取消时
立刻中断在途的 LLM 调用，已完成的工作保留，再点生成只补剩余。不变量：数据库写入
只发生在调度循环里，永远不会被取消打断——能被取消的协程里只有 LLM 调用。

进度落库（ai_jobs 表）+ 进程内注册表（只用于「立刻中断」）+ 启动扫描兜底进程
重启。接口契约与 render_jobs 同构，前端沿用导出的轮询模式。
"""

from __future__ import annotations

import asyncio
import logging
import shutil
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.review import has_errors
from app.db.session import SessionLocal
from app.models import AiJob, Project, Shot
from app.schemas.api import AiJobCreate, AiJobOut, AiJobShotOut, ShotOut
from app.schemas.scene import validate_scene
from app.services import metrics as metrics_service
from app.services import projects as projects_service
from app.services import render as render_service
from app.services.director import (
    STEP_INITIAL_REVIEW,
    STEP_RECHECK,
    STEP_REVISE,
    Director,
    RefineEvent,
    RefineResult,
    RefineRound,
    SceneGenResult,
    _round_record,
)
from app.services.llm import LLMError, get_llm
from app.services.render import RenderError

# 内部约定：projects_service 的 _review_shots / _scene_payload / _store_generated_scene
# 是 projects 与 ai_jobs 共用的分镜管线实现（任务与同步路径必须同口径），改名需两处同步。

logger = logging.getLogger(__name__)

KIND_STORYBOARD = "storyboard"
KIND_AI_REFINE = "ai_refine"

STATUS_PENDING = "pending"
STATUS_RUNNING = "running"
STATUS_SUCCEEDED = "succeeded"
STATUS_FAILED = "failed"
STATUS_CANCELLED = "cancelled"
ACTIVE_STATUSES = (STATUS_PENDING, STATUS_RUNNING)
TERMINAL_STATUSES = (STATUS_SUCCEEDED, STATUS_FAILED, STATUS_CANCELLED)

# 明细条目（shots[] / steps[]）的状态：running/pending 是进行中，其余是终态。
DETAIL_ACTIVE = ("pending", "running")

_CANCELLED = object()
"""被取消的工作单元的返回哨兵：调度循环据此标记取消，而不是让取消异常往外冒。"""

# 任务级失败的错误码里，设计文档枚举之外的一个：调度器自身异常（bug / 落库失败）。
# 不是 llm_error（没有 LLM 网络问题），也不是 interrupted（进程没有重启）。
ERROR_INTERNAL = "internal_error"

# 进程关闭时给调度协程的优雅收尾宽限（request_cancel 之后通常秒级结束）。
_SHUTDOWN_GRACE_SECONDS = 5.0


class JobConflictError(Exception):
    """HTTP 409：job_already_running（重复发起）或 project_job_running（受保护路由）。

    message 是人类可读的通用文案（前端按 kind 换词仍以 code 为键），409 detail 恒带。
    """

    def __init__(self, *, code: str, job: AiJob | None, message: str) -> None:
        super().__init__(code)
        self.code = code
        self.job = job
        self.message = message


class _TaskFailure(Exception):
    """任务级失败：调度器据此把任务置 failed 与对应错误码。"""

    def __init__(self, *, code: str | None, message: str, result: dict | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.result = result


# ---------------------------------------------------------------------------
# 纯逻辑：进度换算与步骤文案（node 无关，单测直接覆盖）
# ---------------------------------------------------------------------------


def progress_ratio(done: int, total: int) -> float:
    """0~1 的进度；没有可执行单元时任务立即完成，按 1.0 计。"""
    return 1.0 if total <= 0 else round(done / total, 4)


def shot_step_label(
    ordinal: int, total: int, title: str, *, attempt: int = 0, max_attempts: int = 3
) -> str:
    """进行中镜头的步骤文案：生成分镜 x/N：标题（· 第 k/3 次校验重试）。"""
    label = f"生成分镜 {ordinal}/{total}：{title}"
    if attempt:
        label += f" · 第 {attempt}/{max_attempts} 次校验重试"
    return label


def refine_steps(max_rounds: int) -> list[dict]:
    """ai_refine 的 steps[] 明细骨架：固定次序的 2R+1 步（初始评审 + 每轮修改、复评）。

    条目形态是前后端契约：step_kind（initial_review / revise / recheck，PR 后端二定死，
    前端按它判断阶段）+ round + status；score / attempts 由进度事件补上。
    """
    steps = [{"step_kind": STEP_INITIAL_REVIEW, "round": 0, "status": "pending"}]
    for round_index in range(1, max_rounds + 1):
        steps.append({"step_kind": STEP_REVISE, "round": round_index, "status": "pending"})
        steps.append({"step_kind": STEP_RECHECK, "round": round_index, "status": "pending"})
    return steps


def refine_step_label(
    step_kind: str, round_index: int, *, attempt: int = 0, max_attempts: int = 3
) -> str:
    """进行中步骤的文案（设计 Part B §2）：AI 优化：第 1 轮修改（第 2/3 次校验重试）。"""
    if step_kind == STEP_REVISE:
        label = f"AI 优化：第 {round_index} 轮修改"
        if attempt:
            label += f"（第 {attempt}/{max_attempts} 次校验重试）"
        return label
    if step_kind == STEP_RECHECK:
        return f"AI 优化：第 {round_index} 轮复评"
    return "AI 优化：初始评审"


def resolve_max_rounds(request: dict, default: int) -> int:
    """评审轮数上限：请求显式给出优先，否则系统缺省；钳到 1..4（契约与 AiJobCreate 一致）。"""
    raw = request.get("max_rounds")
    if raw is None:
        value = default
    else:
        try:
            value = int(raw)
        except (TypeError, ValueError):
            value = default
    return max(1, min(4, value))


def _shot_payload(shot: Shot) -> dict:
    """分镜的接口形态（ShotOut），放进任务 result.shot：前端按它做可撤销并入。"""
    return ShotOut.model_validate(shot).model_dump(mode="json")


def refine_round_out(round_: RefineRound) -> dict:
    """RefineOut.rounds 的条目形态（RefineRoundOut，键名 index）：与同步接口同构，
    前端按 index 显示「第 N 轮」。版本轨迹的键名是 round（_round_record），不要混用。"""
    return {
        "index": round_.index,
        "score_before": round_.score_before,
        "issues": round_.issues,
        "applied": round_.applied,
        "note": round_.note,
    }


def refine_result_payload(result: RefineResult, shot: Shot) -> dict:
    """正常结束的任务 result：与 RefineOut 同构（Part B §2.3），含完整 shot。"""
    return {
        "changed": result.changed,
        "initial_score": result.initial_score,
        "final_score": result.final_score,
        "verdict": result.verdict,
        "rounds": [refine_round_out(item) for item in result.rounds],
        "remaining_issues": result.remaining_issues,
        "shot": _shot_payload(shot),
    }


def refine_backfill_payload(snapshot: dict, shot: Shot) -> dict:
    """补写终态（取消 / 失败但已有采纳轮）的任务 result：契约要求与 RefineOut 同构且含 shot。

    快照来自 adopted 事件（截至中断时评分最高的版本）；rounds 停在已完成的部分。
    """
    return {
        "changed": True,
        "initial_score": int(snapshot["initial_score"]),
        "final_score": int(snapshot["score"]),
        "verdict": str(snapshot["verdict"]),
        "rounds": [refine_round_out(item) for item in snapshot["rounds"]],
        "remaining_issues": list(snapshot["issues"]),
        "shot": _shot_payload(shot),
    }


def ai_job_out(job: AiJob, *, now: datetime | None = None) -> AiJobOut:
    """把任务行展开成接口契约：明细从 detail JSON 取出，耗时按 started_at 即时算。"""
    detail = job.detail if isinstance(job.detail, dict) else {}
    shots = [
        AiJobShotOut(
            shot_id=str(item.get("shot_id") or ""),
            title=str(item.get("title") or ""),
            status=str(item.get("status") or "pending"),
            attempts=int(item.get("attempts") or 0),
        )
        for item in detail.get("shots") or []
        if isinstance(item, dict)
    ]
    steps = [item for item in detail.get("steps") or [] if isinstance(item, dict)]
    ok_count = sum(1 for shot in shots if shot.status == "ok")
    end = job.finished_at or now or datetime.now(UTC)
    elapsed = (end - job.started_at).total_seconds() if job.started_at else 0.0
    return AiJobOut(
        id=job.id,
        project_id=job.project_id,
        kind=job.kind,
        status=job.status,
        progress=job.progress,
        done=int(detail.get("done") or 0),
        total=int(detail.get("total") or 0),
        shots_ok=ok_count,
        phase=detail.get("phase"),
        current_step=job.current_step,
        shots=shots,
        steps=steps,
        target_shot_id=job.target_shot_id,
        result=job.result,
        cancel_requested=job.cancel_requested_at is not None,
        error_code=job.error_code,
        error=job.error,
        elapsed_seconds=round(max(0.0, elapsed), 3),
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
    )


# ---------------------------------------------------------------------------
# 进程内注册表：任务句柄只用于「立刻中断」，状态的事实来源在数据库
# ---------------------------------------------------------------------------


@dataclass
class _JobHandle:
    """一个在跑任务的进程内句柄。

    units 是当前在途的可取消工作单元（LLM 调用）；wake 由工作单元内的回调置位，
    唤醒调度循环把内存里的进度快照落库。
    """

    task: asyncio.Task | None = None
    cancel_event: asyncio.Event = field(default_factory=asyncio.Event)
    """用户已请求取消（取消接口置位）。"""
    fail_event: asyncio.Event = field(default_factory=asyncio.Event)
    """任一镜头遇到网络级失败（工作单元自己置位）：还没开跑的镜头不再发起。"""
    wake: asyncio.Event = field(default_factory=asyncio.Event)
    units: set[asyncio.Future] = field(default_factory=set)

    def request_cancel(self) -> None:
        """请求取消：置事件（镜头边界兜底）并取消全部在途单元（LLM 连接立刻断开）。"""
        self.cancel_event.set()
        for unit in self.units:
            unit.cancel()

    async def run_unit(self, coro) -> object:
        """跑一个可取消工作单元（LLM 调用）。被取消时返回哨兵而不抛异常：
        工作协程不受取消影响，数据库写入永远只发生在调度循环里。"""
        if self.cancel_event.is_set():
            # 取消可能在「上一次落库提交」期间到达（此时 units 为空，request_cancel
            # 遍历不到任何单元）：入口再查一次，不再启动新的 LLM 调用。
            coro.close()
            return _CANCELLED
        unit = asyncio.ensure_future(coro)
        self.units.add(unit)
        try:
            return await unit
        except asyncio.CancelledError:
            if unit.cancelled():
                return _CANCELLED
            raise  # 外层（进程关闭）的取消不属于这个单元，继续往上抛
        finally:
            self.units.discard(unit)


# 进程内注册表：单进程语义（设计 §3.2）。多 worker 部署时它只覆盖本进程的任务，
# 跨进程靠数据库里的 cancel_requested / status 标记与各自进程的启动扫描。
_handles: dict[str, _JobHandle] = {}


def _open_session() -> AsyncSession:
    """调度循环的会话工厂：与请求会话独立。测试换成绑定测试事务的会话。"""
    return SessionLocal()


def _spawn(job_id: str) -> None:
    """发起调度协程并登记句柄。测试可把它换成不启动的版本（任务停在 pending）。"""
    handle = _JobHandle()
    # 句柄显式传参：shutdown_jobs 会先清注册表再发优雅取消，尚未首次执行的调度协程
    # 若回查注册表会拿到全新句柄（cancel_event 未置位），优雅取消信号就丢了。
    handle.task = asyncio.create_task(_run_job(job_id, handle))
    _handles[job_id] = handle


# ---------------------------------------------------------------------------
# 查询与三个任务接口的服务层
# ---------------------------------------------------------------------------


async def get_ai_job(db, job_id: str) -> AiJob:
    job = await db.get(AiJob, job_id)
    if job is None:
        raise projects_service.NotFoundError("AI 任务不存在")
    return job


async def find_active_job(db, project_id: str) -> AiJob | None:
    """项目当前进行中的 AI 任务（不分 kind）；守卫与重复发起都认它。"""
    return await db.scalar(
        select(AiJob)
        .where(AiJob.project_id == project_id, AiJob.status.in_(ACTIVE_STATUSES))
        .order_by(AiJob.created_at.desc())
        .limit(1)
    )


async def get_latest_job(db, project_id: str) -> AiJob | None:
    """最近一条任务（进入页面恢复进度用）；没有则 None → 204。

    id 做次级排序只是保证 created_at 打平时结果稳定（id 是随机 uuid，不代表先后）；
    生产里每次发起是独立事务，时间戳微秒级不会打平。
    """
    await projects_service.get_project(db, project_id)
    return await db.scalar(
        select(AiJob)
        .where(AiJob.project_id == project_id)
        .order_by(AiJob.created_at.desc(), AiJob.id.desc())
        .limit(1)
    )


def _is_active_index_violation(error: IntegrityError) -> bool:
    """是否撞上 uq_ai_jobs_active：只有唯一索引冲突翻译成 409，
    其他完整性错误（FK 等）照常抛出，不掩盖成冲突。"""
    orig = error.orig
    constraint = getattr(getattr(orig, "diag", None), "constraint_name", None)
    return constraint == "uq_ai_jobs_active" or "uq_ai_jobs_active" in str(orig)


async def start_ai_job(db, project_id: str, payload: AiJobCreate) -> AiJob:
    """发起任务：短事务插入 pending，登记调度协程后立即返回（202）。"""
    if payload.kind not in RUNNERS:
        supported = "、".join(sorted(RUNNERS))
        raise ValueError(f"AI 任务类型 {payload.kind} 暂未支持，目前支持：{supported}")
    if payload.kind == KIND_STORYBOARD:
        project = await projects_service.get_project(db, project_id, with_shots=True)
        if not project.shots:
            raise ValueError("还没有分镜脚本，请先生成脚本")
    elif payload.kind == KIND_AI_REFINE:
        shot = await projects_service.get_shot(db, str(payload.shot_id))
        if not shot.scene:
            raise ValueError("该分镜还没有场景，请先生成分镜")
    active = await find_active_job(db, project_id)
    if active is not None:
        raise JobConflictError(
            code="job_already_running",
            job=active,
            message="已有任务进行中，可取消后再试",
        )
    job = AiJob(
        project_id=project_id,
        kind=payload.kind,
        target_shot_id=payload.shot_id if payload.kind == KIND_AI_REFINE else None,
        detail={"request": payload.to_request()},
    )
    db.add(job)
    try:
        await db.commit()
    except IntegrityError as error:
        # 并发发起撞上部分唯一索引：返回已在跑的那个任务，前端接管显示。
        # 其他完整性错误（FK 等）不是冲突，照常抛出，不掩盖成 409。
        await db.rollback()
        if not _is_active_index_violation(error):
            raise
        active = await find_active_job(db, project_id)
        if active is None:
            raise
        raise JobConflictError(
            code="job_already_running",
            job=active,
            message="已有任务进行中，可取消后再试",
        ) from None
    await db.refresh(job)
    _spawn(job.id)
    return job


async def cancel_job(db, job_id: str) -> AiJob:
    """取消（幂等）：已结束的任务原样返回；在跑的登记取消请求并立刻中断在途单元。

    还没开跑的任务直接置 cancelled，调度器开头的状态检查会让它退出。取消打到已
    结束的任务时条件 UPDATE 不生效，原样返回（取消与完成竞争只有一方生效）。
    """
    job = await get_ai_job(db, job_id)
    if job.status in TERMINAL_STATUSES:
        return job
    await db.execute(
        update(AiJob)
        .where(AiJob.id == job.id, AiJob.status.in_(ACTIVE_STATUSES))
        .values(cancel_requested_at=func.now())
    )
    if job.status == STATUS_PENDING:
        await db.execute(
            update(AiJob)
            .where(AiJob.id == job.id, AiJob.status == STATUS_PENDING)
            .values(status=STATUS_CANCELLED, finished_at=func.now())
        )
    await db.commit()
    handle = _handles.get(job.id)
    if handle is not None:
        handle.request_cancel()
    await db.refresh(job)
    return job


# ---------------------------------------------------------------------------
# 进程重启兜底
# ---------------------------------------------------------------------------


async def interrupt_stale_jobs(db) -> int:
    """把残留的 pending / running 任务置终态：已请求取消的置 cancelled（明细剩余条目
    标 cancelled），其余 failed + interrupted（剩余条目标 skipped）——明细与终态一致，
    前端照实显示「中断前完成了哪些镜」，并清掉进行中的步骤文案残影。补写候选在内存里，
    进程重启已丢失，补写终态无从产生（result 保持空，前端按 interrupted 提示）。
    部分唯一索引只约束进行中的行，置完终态即释放。"""
    stale = (await db.execute(select(AiJob).where(AiJob.status.in_(ACTIVE_STATUSES)))).scalars()
    jobs = list(stale)
    for job in jobs:
        user_cancelled = job.cancel_requested_at is not None
        job.status = STATUS_CANCELLED if user_cancelled else STATUS_FAILED
        if not user_cancelled:
            job.error_code = "interrupted"
            job.error = "服务重启导致任务中断；已完成的镜头已保留，可重新发起补齐剩余镜头"
        job.finished_at = func.now()
        job.current_step = None
        detail = job.detail if isinstance(job.detail, dict) else {}
        updated = False
        new_detail = dict(detail)
        for key in ("shots", "steps"):
            items = detail.get(key)
            if isinstance(items, list):
                new_detail[key] = [
                    {**item, "status": "cancelled" if user_cancelled else "skipped"}
                    if isinstance(item, dict) and item.get("status") in DETAIL_ACTIVE
                    else item
                    for item in items
                ]
                updated = True
        if updated:
            job.detail = new_detail
    await db.commit()
    return len(jobs)


async def scan_at_startup() -> None:
    """lifespan 启动钩子：清理上个进程残留的任务。数据库暂不可用时只警告。

    单进程语义（设计 §3.2）：本扫描不区分任务是哪个进程的——多 worker 部署时它会
    把其他 worker 正在跑的任务也置终态。当前部署是单 uvicorn 进程；将来多 worker
    须先给任务加进程归属（如 worker id 列）再放开。
    """
    try:
        async with _open_session() as session:
            count = await interrupt_stale_jobs(session)
    except Exception as error:  # noqa: BLE001 - 启动扫描失败不阻止 API 启动
        logger.warning("启动扫描残留 AI 任务失败：%s", error)
        return
    if count:
        logger.warning("启动扫描：把 %d 个残留 AI 任务置为终态", count)


async def shutdown_jobs() -> None:
    """进程关闭：先 request_cancel 优雅打断在途 LLM 单元（调度协程自己走取消收尾，
    已完成镜头正常落库），给一段宽限；超时再硬取消协程。最后尽力把仍活跃的任务置
    终态（失败靠启动扫描兜底）。"""
    handles = list(_handles.values())
    _handles.clear()
    for handle in handles:
        handle.request_cancel()
    tasks = [handle.task for handle in handles if handle.task is not None]
    if tasks:
        try:
            await asyncio.wait_for(
                asyncio.gather(*tasks, return_exceptions=True), timeout=_SHUTDOWN_GRACE_SECONDS
            )
        except TimeoutError:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
    try:
        async with _open_session() as session:
            await interrupt_stale_jobs(session)
    except Exception as error:  # noqa: BLE001 - 关闭路径尽力而为
        logger.warning("关闭时置残留任务终态失败：%s", error)


# ---------------------------------------------------------------------------
# 调度协程
# ---------------------------------------------------------------------------


async def _run_job(job_id: str, handle: _JobHandle) -> None:
    try:
        async with _open_session() as session:
            await _run_job_session(session, job_id, handle)
    except asyncio.CancelledError:
        raise  # 进程关闭：启动扫描 / 关闭钩子兜底置终态
    except Exception:
        logger.exception("AI 任务 %s 异常退出", job_id)
        try:
            async with _open_session() as session:
                # WHERE 含 pending：claim 之前的瞬时异常（会话建连、首查失败）也要把
                # 任务置终态，否则它永远占着部分唯一索引，项目无法再发起任何任务。
                await _finish(
                    session,
                    job_id,
                    STATUS_FAILED,
                    error_code=ERROR_INTERNAL,
                    error="任务内部异常，请重新发起",
                )
        except Exception:
            logger.exception("AI 任务 %s 置失败终态也未成功，等启动扫描兜底", job_id)
    finally:
        _handles.pop(job_id, None)


async def _run_job_session(session: AsyncSession, job_id: str, handle: _JobHandle) -> None:
    job = await session.get(AiJob, job_id)
    if job is None or job.status != STATUS_PENDING:
        return  # 取消打到还没开跑的任务：开头检查状态后退出
    claim = await session.execute(
        update(AiJob)
        .where(AiJob.id == job_id, AiJob.status == STATUS_PENDING)
        .values(status=STATUS_RUNNING, started_at=func.now())
    )
    await session.commit()
    if claim.rowcount == 0:
        return  # 与「取消打到还没开跑」竞争失败：任务已被置 cancelled
    runner = RUNNERS.get(job.kind)
    if runner is None:  # 防御：发起入口已经挡过一次
        await _finish(
            session,
            job_id,
            STATUS_FAILED,
            error_code=ERROR_INTERNAL,
            error=f"AI 任务类型 {job.kind} 暂未支持",
        )
        return
    try:
        await runner(session, job, handle)
    except _TaskFailure as failure:
        await _finish(
            session,
            job_id,
            STATUS_FAILED,
            error_code=failure.code,
            error=failure.message,
            result=failure.result,
        )
    except LLMError as error:
        await _finish(session, job_id, STATUS_FAILED, error_code="llm_error", error=str(error))


async def _finish(
    session: AsyncSession,
    job_id: str,
    status: str,
    *,
    error_code: str | None = None,
    error: str | None = None,
    result: dict | None = None,
) -> None:
    """置终态。条件 UPDATE（WHERE status IN pending/running）保证取消与完成竞争只有
    一方生效，也覆盖「还没 claim 就异常退出」的 pending 任务（不能留在索引里）。"""
    await session.rollback()  # 异常路径可能留下中间态事务；终态独立提交
    values: dict = {"status": status, "finished_at": func.now()}
    if error_code is not None:
        values["error_code"] = error_code
    if error is not None:
        values["error"] = error
    if result is not None:
        values["result"] = result
    claim = await session.execute(
        update(AiJob).where(AiJob.id == job_id, AiJob.status.in_(ACTIVE_STATUSES)).values(**values)
    )
    await session.commit()
    if claim.rowcount == 0:
        logger.warning(
            "AI 任务 %s 置 %s 未生效：任务已不在 pending/running（取消/完成竞争）", job_id, status
        )


async def _cancel_requested(session: AsyncSession, job_id: str) -> bool:
    """镜头边界兜底：读一次数据库里的取消标记（注册表事件覆盖不到多进程的未来）。"""
    value = await session.scalar(select(AiJob.cancel_requested_at).where(AiJob.id == job_id))
    return value is not None


# ---------------------------------------------------------------------------
# storyboard runner：review → shots → finalize
# ---------------------------------------------------------------------------


@dataclass
class _Live:
    """内存里的进度快照。工作单元的回调只改这里并置 wake；落库由调度循环统一做。"""

    phase: str
    total: int
    done: int = 0
    current_step: str | None = None
    shots: list[dict] = field(default_factory=list)
    steps: list[dict] = field(default_factory=list)
    request: dict = field(default_factory=dict)

    def detail(self) -> dict:
        """每次持久化都生成新 dict：SQLAlchemy 不跟踪 JSON 列的原地修改。"""
        return {
            "phase": self.phase,
            "done": self.done,
            "total": self.total,
            "shots": [dict(item) for item in self.shots],
            "steps": [dict(item) for item in self.steps],
            "request": dict(self.request),
        }


@dataclass
class _ShotOutcome:
    """一个镜头工作单元的结局：成功带结果，网络级失败带异常，取消 / 停止带标记。

    cancelled 是在途单元被打断（用户取消）；stopped 是停止信号置位后没开跑，
    不决定中止原因——原因由先到场的 error / 取消事件决定。
    """

    shot_id: str
    result: SceneGenResult | None = None
    error: Exception | None = None
    cancelled: bool = False
    stopped: bool = False


async def _run_storyboard(session: AsyncSession, job: AiJob, handle: _JobHandle) -> None:
    request = dict((job.detail or {}).get("request") or {})
    regenerate = bool(request.get("regenerate"))
    confirm_review_errors = bool(request.get("confirm_review_errors"))

    project = (
        await session.execute(
            select(Project).where(Project.id == job.project_id).options(selectinload(Project.shots))
        )
    ).scalar_one_or_none()
    if project is None:  # 防御：删除项目被守卫挡住，正常到不了这里
        raise _TaskFailure(code=None, message="项目不存在，任务中止")

    ordered = sorted(project.shots, key=lambda item: item.order_index)
    targets = [
        (index, shot)
        for index, shot in enumerate(ordered)
        if regenerate or shot.dsl_status != "ok" or not shot.scene
    ]
    director = Director(get_llm())
    max_attempts = max(1, get_settings().llm_max_repair_attempts)
    concurrency = max(1, get_settings().llm_concurrency)
    with_review = bool(targets) and not regenerate

    live = _Live(
        phase="review" if with_review else "shots",
        total=len(targets) + (1 if with_review else 0),
        request=request,
        shots=[
            {"shot_id": shot.id, "title": shot.title, "status": "pending", "attempts": 0}
            for _, shot in targets
        ],
    )
    states = {item["shot_id"]: item for item in live.shots}
    shots_by_id = {shot.id: shot for _, shot in targets}

    async def persist() -> None:
        job.progress = progress_ratio(live.done, live.total)
        job.current_step = live.current_step
        job.detail = live.detail()
        await session.commit()

    # ---- review + shots：LLM 调用放进可取消单元，调度循环逐镜取结果、落库、更新进度。
    # 失败统一走下面的 except：排空在途 worker（不留孤儿协程）、明细收尾（P3-3），
    # 再由上层按错误码置终态。
    semaphore = asyncio.Semaphore(concurrency)
    pending: dict[asyncio.Task, str] = {}
    abort: str | None = None
    failure: LLMError | None = None
    try:
        # ---- review：首次生成先跑内容审核，error 级问题阻塞（确认后带标记重新发起）----
        if with_review:
            live.current_step = "审核脚本内容"
            await persist()
            issues = await handle.run_unit(
                projects_service._review_shots(director, project, targets)
            )
            if issues is _CANCELLED:
                await _abort_cancelled(session, job, live)
                return
            if has_errors(issues) and not confirm_review_errors:
                blocked = projects_service.ReviewBlockedError(issues)
                raise _TaskFailure(
                    code="review_blocked",
                    message=str(blocked),
                    result={"issues": [issue.as_dict() for issue in issues]},
                )
            live.done = 1
            live.phase = "shots"
            live.current_step = None
            await persist()

        # ---- shots：LLM 调用放进可取消单元，调度循环逐镜取结果、落库、更新进度 ----

        for ordinal, (index, shot) in enumerate(targets, start=1):
            state = states[shot.id]

            async def worker(shot=shot, ordinal=ordinal, state=state, index=index) -> _ShotOutcome:
                async with semaphore:
                    if handle.cancel_event.is_set() or handle.fail_event.is_set():
                        return _ShotOutcome(shot_id=shot.id, stopped=True)
                    state["status"] = "running"
                    live.current_step = (
                        shot_step_label(ordinal, len(targets), shot.title)
                        if concurrency == 1
                        else f"生成分镜 {live.done}/{len(targets)}"
                    )
                    handle.wake.set()
                    started = time.perf_counter()

                    def on_attempt(attempt: int) -> None:
                        state["attempts"] = attempt
                        if concurrency == 1:
                            live.current_step = shot_step_label(
                                ordinal,
                                len(targets),
                                shot.title,
                                attempt=attempt,
                                max_attempts=max_attempts,
                            )
                        logger.info(
                            "AI 任务 %s 分镜「%s」第 %d 次校验未通过，开始重试（已 %.1f 秒）",
                            job.id,
                            shot.title,
                            attempt,
                            time.perf_counter() - started,
                        )
                        handle.wake.set()

                    try:
                        result = await handle.run_unit(
                            director.scene(
                                **projects_service._scene_payload(
                                    project, shot, index=index, total=len(ordered)
                                ),
                                on_attempt=on_attempt,
                            )
                        )
                    except LLMError as error:
                        # 网络级失败：置停止信号，还没开跑的镜头不再发起（中止其余镜头）。
                        handle.fail_event.set()
                        return _ShotOutcome(shot_id=shot.id, error=error)
                    elapsed = time.perf_counter() - started
                    if result is _CANCELLED:
                        logger.info(
                            "AI 任务 %s 分镜「%s」在第 %.1f 秒被取消", job.id, shot.title, elapsed
                        )
                        return _ShotOutcome(shot_id=shot.id, cancelled=True)
                    state["attempts"] = result.attempts
                    logger.info(
                        "AI 任务 %s 分镜「%s」场景生成耗时 %.1f 秒（尝试 %d 次，%s）",
                        job.id,
                        shot.title,
                        elapsed,
                        result.attempts,
                        "通过校验" if result.success else "未通过校验，保留旧场景",
                    )
                    return _ShotOutcome(shot_id=shot.id, result=result)

            pending[asyncio.ensure_future(worker())] = shot.id

        while pending:
            waiter = asyncio.ensure_future(handle.wake.wait())
            try:
                done, _ = await asyncio.wait(
                    set(pending) | {waiter}, return_when=asyncio.FIRST_COMPLETED
                )
            finally:
                waiter.cancel()
            dirty = False
            if handle.wake.is_set():
                handle.wake.clear()
                dirty = True
            for task in done - {waiter}:
                outcome = task.result()
                state = states[pending.pop(task)]
                if outcome.stopped:
                    continue  # 因停止信号没开跑：终态由 abort 类型统一标记（cancelled / skipped）
                if outcome.cancelled:
                    if state["status"] in DETAIL_ACTIVE:
                        state["status"] = "cancelled"
                    abort = abort or "cancelled"
                    dirty = True
                elif outcome.error is not None:
                    state["status"] = "error"
                    failure = outcome.error
                    dirty = True
                else:
                    shot = shots_by_id[outcome.shot_id]
                    # 先落库提交（设计 §6：完成一镜存一镜）——崩溃窗口内镜头不丢，
                    # 重发时该镜 dsl_status 已 ok，不会被重复生成。
                    await projects_service._store_generated_scene(session, shot, outcome.result)
                    await session.commit()
                    # 再标 ok/error、done 加一（进度与明细随后一起提交）。
                    state["status"] = "ok" if outcome.result.success else "error"
                    state["attempts"] = outcome.result.attempts
                    live.done += 1
                    dirty = True
            if abort is None:
                # 镜头边界兜底：读一次数据库里的取消标记（设计 §6）；注册表事件是本进程的快捷通知。
                cancel_hit = (
                    await _cancel_requested(session, job.id) or handle.cancel_event.is_set()
                )
                if cancel_hit:
                    abort = "cancelled"  # 用户取消与网络失败同时发生时，取消优先
                elif failure is not None:
                    abort = "llm_error"
                if abort is not None:
                    handle.request_cancel()
            if dirty or abort is not None:
                # persist 以 commit 收尾：接下来的等待（LLM 在途）不占用数据库事务。
                await persist()
    except Exception:
        # 调度器自身异常退出（bug、落库失败、审核 LLM 网络错误）：排空在途 worker——
        # 取消它们的 LLM 单元、取回全部结果，不留孤儿协程在后台继续烧 token；并把明细
        # 收成与终态一致（P3-3，会话可能已坏，尽力而为），随后按对应错误码置终态。
        logger.exception("AI 任务 %s 调度异常退出，排空在途 worker 并收尾明细", job.id)
        handle.request_cancel()
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        try:
            await _settle_detail(session, job, live)
        except Exception:
            logger.warning("AI 任务 %s 明细收尾失败，由终态置写与启动扫描兜底", job.id)
        raise

    if abort == "cancelled":
        await _abort_cancelled(session, job, live)
        return
    if abort == "llm_error":
        # 网络级失败中止剩余镜头：已落库的保留，没到终态的标 skipped，明细与终态一致。
        await _settle_detail(session, job, live)
        raise _TaskFailure(code="llm_error", message=str(failure))

    # ---- finalize：全部 ok 时项目状态置 storyboarded（与同步路径同一口径）----
    live.phase = "finalize"
    live.current_step = None
    await persist()
    project.llm_provider = director.provider
    if all(shot.dsl_status == "ok" for shot in ordered):
        project.status = "storyboarded"
    await metrics_service.record(
        session,
        project_id=project.id,
        kind="storyboard_generated",
        value=sum(1 for shot in ordered if shot.dsl_status == "ok"),
    )
    live.done = live.total
    await persist()
    await _finish(session, job.id, STATUS_SUCCEEDED)


async def _settle_detail(
    session: AsyncSession, job: AiJob, live: _Live, *, active_to: str = "skipped"
) -> None:
    """终态收尾（P3-3）：明细里没到终态的条目标 active_to、清 current_step，随进度
    一起提交。取消收尾与各失败路径（review_blocked / llm_error / internal_error）
    共用——明细要与终态一致，不留「6 镜 pending、步骤文案还停在审核中」的残影。
    已落库（ok）与校验失败（error）的镜头保持原样。"""
    for item in live.shots:
        if item["status"] in DETAIL_ACTIVE:
            item["status"] = active_to
    live.current_step = None
    job.progress = progress_ratio(live.done, live.total)
    job.current_step = live.current_step
    job.detail = live.detail()
    await session.commit()


async def _abort_cancelled(session: AsyncSession, job: AiJob, live: _Live) -> None:
    """取消收尾：其余镜头标 cancelled，任务置 cancelled（已完成镜头保留）。"""
    await _settle_detail(session, job, live, active_to="cancelled")
    await _finish(session, job.id, STATUS_CANCELLED)


# ---------------------------------------------------------------------------
# ai_refine runner：单镜的「评审 → 修改 → 复评」回路，2R+1 步
# ---------------------------------------------------------------------------


async def _run_ai_refine(session: AsyncSession, job: AiJob, handle: _JobHandle) -> None:
    """单镜 AI 优化任务：整个 refine_scene 是一个可取消工作单元（LLM 调用可中断；
    渲染静帧在线程里打断不了，子进程 120 秒自超时）。进度事件回调只改内存快照并置
    wake，落库由这里统一做——数据库写入永远只发生在调度循环里。取消或 LLM 失败时，
    已有采纳轮的把内存里最后采纳的版本补写一次（API 进程重启则内存丢失、无从补写）。
    """
    request = dict((job.detail or {}).get("request") or {})
    max_rounds = resolve_max_rounds(request, get_settings().refine_max_rounds)
    max_attempts = max(1, get_settings().llm_max_repair_attempts)

    shot = await session.get(Shot, job.target_shot_id)
    if shot is None or shot.project_id != job.project_id:  # 防御：发起入口已按项目校验过
        raise _TaskFailure(code=ERROR_INTERNAL, message="目标分镜不存在，任务中止")
    if not shot.scene:
        raise _TaskFailure(code=ERROR_INTERNAL, message="该分镜还没有场景，任务中止")

    director = Director(get_llm())
    locked = {str(item) for item in (shot.locked_elements or [])}
    base_props = {"subtitles": shot.subtitles or [], "narrationCues": shot.narration_cues or []}
    tmp_dir = render_service.renders_root() / "tmp" / "refine" / f"{shot.id}-{uuid.uuid4().hex[:8]}"

    live = _Live(
        phase="refine",
        total=1 + 2 * max_rounds,
        steps=refine_steps(max_rounds),
        request=request,
    )
    adopted: dict | None = None

    def accept(candidate: dict) -> dict:
        # 与 ai_edit_scene / 同步 ai_refine_shot 相同的锁定语义：回填后不合法就拒绝候选。
        merged = validate_scene(
            projects_service._apply_locked_elements(shot.scene, candidate, locked)
        )
        if not merged.success:
            raise ValueError("修改与锁定的元素冲突")
        return merged.scene

    def on_event(event: RefineEvent) -> None:
        nonlocal adopted
        item = live.steps[event.step]
        if event.kind == "step_start":
            item["status"] = "running"
            live.current_step = refine_step_label(event.step_kind, event.round)
        elif event.kind == "attempt":
            item["attempts"] = event.attempts
            live.current_step = refine_step_label(
                event.step_kind, event.round, attempt=event.attempts, max_attempts=max_attempts
            )
            logger.info(
                "AI 任务 %s 优化「%s」第 %d 轮修改：第 %d 次校验未通过，开始重试",
                job.id,
                shot.title,
                event.round,
                event.attempts,
            )
        elif event.kind == "step_end":
            item["status"] = event.status
            if event.score is not None:
                item["score"] = event.score
            if event.attempts:
                item["attempts"] = event.attempts
            live.done += 1
            live.current_step = None
        elif event.kind == "adopted":
            adopted = event.candidate
            logger.info(
                "AI 任务 %s 优化「%s」第 %d 轮采纳候选（%d → %d 分）",
                job.id,
                shot.title,
                event.round,
                event.candidate["initial_score"],
                event.candidate["score"],
            )
        handle.wake.set()

    async def persist() -> None:
        job.progress = progress_ratio(live.done, live.total)
        job.current_step = live.current_step
        job.detail = live.detail()
        await session.commit()

    async def settle(*, running_to: str, pending_to: str) -> None:
        """明细收尾：没到终态的步骤按结局标记，与任务终态一致，不留 running 残影。"""
        for item in live.steps:
            if item["status"] == "running":
                item["status"] = running_to
            elif item["status"] == "pending":
                item["status"] = pending_to
        live.current_step = None
        await persist()

    async def backfill() -> dict | None:
        """已有采纳轮时把内存里最后采纳的版本补写一次（同正常结束的一个场景版本）。"""
        nonlocal adopted
        if adopted is None:
            return None
        snapshot = adopted
        adopted = None
        await projects_service._apply_refine_result(
            session,
            shot,
            scene=snapshot["scene"],
            layout=snapshot["layout"],
            trace=[
                *[_round_record(item) for item in snapshot["rounds"]],
                {
                    "final_score": snapshot["score"],
                    "verdict": snapshot["verdict"],
                    "issues": snapshot["issues"],
                },
            ],
        )
        logger.info(
            "AI 任务 %s 优化「%s」补写最后采纳的版本（%d → %d 分）",
            job.id,
            shot.title,
            snapshot["initial_score"],
            snapshot["score"],
        )
        return refine_backfill_payload(snapshot, shot)

    unit: asyncio.Future | None = None
    try:
        await persist()  # 初始明细（steps 全 pending）先可见
        cancelled = handle.cancel_event.is_set()
        result: RefineResult | None = None
        if not cancelled:
            unit = asyncio.ensure_future(
                director.refine_scene(
                    scene=shot.scene,
                    shot_id=shot.id,
                    shot_title=shot.title,
                    narration=shot.narration,
                    visual=shot.visual,
                    duration=shot.duration,
                    locked_elements=sorted(locked),
                    render_frames=lambda candidate: projects_service._render_critique_frames(
                        candidate, base_props, tmp_dir
                    ),
                    accept=accept,
                    max_rounds=max_rounds,
                    on_event=on_event,
                )
            )
            handle.units.add(unit)
            while True:
                waiter = asyncio.ensure_future(handle.wake.wait())
                try:
                    done, _ = await asyncio.wait(
                        {unit, waiter}, return_when=asyncio.FIRST_COMPLETED
                    )
                finally:
                    waiter.cancel()
                if handle.wake.is_set():
                    handle.wake.clear()
                    await persist()
                if unit in done:
                    # unit.result() 会把单元里的 LLMError / RenderError 重抛给下面的 except；
                    # 单元被取消则走取消收尾，调度循环不受取消影响。
                    cancelled = unit.cancelled()
                    if not cancelled:
                        result = unit.result()
                    break

        if cancelled:
            backfilled = await backfill()
            await settle(running_to="cancelled", pending_to="cancelled")
            await _finish(session, job.id, STATUS_CANCELLED, result=backfilled)
            return

        assert result is not None  # 非取消路径必带结果（单元异常已重抛）
        # 提前结束（达标 / 无可执行问题 / 修改未过校验 / 锁定冲突）：余步标 skipped。
        await settle(running_to="error", pending_to="skipped")
        live.phase = "finalize"
        await persist()
        if result.changed:
            # 正常结束照现方式写一次（带 manim 的片段在这里渲染回填，失败即任务失败）。
            try:
                await projects_service._apply_refine_result(
                    session,
                    shot,
                    scene=result.scene,
                    layout=result.layout,
                    trace=projects_service._refine_trace(result),
                )
            except Exception as error:
                raise _TaskFailure(
                    code=ERROR_INTERNAL, message=f"写入优化结果失败：{error}"
                ) from error
        live.done = live.total
        await persist()
        await _finish(session, job.id, STATUS_SUCCEEDED, result=refine_result_payload(result, shot))
    except asyncio.CancelledError:
        # 进程关闭的整任务取消：排空在途单元（不留孤儿协程）后上抛，终态由关闭钩子兜底。
        handle.request_cancel()
        if unit is not None and not unit.done():
            unit.cancel()
            await asyncio.gather(unit, return_exceptions=True)
        raise
    except LLMError as error:
        # LLM 网络错误 / 断流：已采纳轮先补写，再置失败（明细：失败步 error，余步 skipped）。
        backfilled = await backfill()
        await settle(running_to="error", pending_to="skipped")
        raise _TaskFailure(code="llm_error", message=str(error), result=backfilled) from error
    except RenderError as error:
        # 评审静帧渲染失败（bundle 缺失等）：无采纳补写口径，按内部错误置失败。
        await settle(running_to="error", pending_to="skipped")
        raise _TaskFailure(code=ERROR_INTERNAL, message=f"评审静帧渲染失败：{error}") from error
    except _TaskFailure:
        raise
    except Exception:
        # 调度器自身异常退出：排空在途单元（不留孤儿协程烧 token），明细尽力收成与
        # 终态一致，随后按 internal_error 置终态（_run_job 的通用兜底）。
        logger.exception("AI 任务 %s 优化调度异常退出，排空在途单元并收尾明细", job.id)
        handle.request_cancel()
        if unit is not None and not unit.done():
            unit.cancel()
            await asyncio.gather(unit, return_exceptions=True)
        try:
            await settle(running_to="skipped", pending_to="skipped")
        except Exception:
            logger.warning("AI 任务 %s 明细收尾失败，由终态置写与启动扫描兜底", job.id)
        raise
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        if unit is not None:
            handle.units.discard(unit)


RUNNERS = {KIND_STORYBOARD: _run_storyboard, KIND_AI_REFINE: _run_ai_refine}
