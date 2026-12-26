/**
 * AI 任务（长任务机制，设计文档 §4/§8 与 Part B §2.3）的纯逻辑：
 * 类型契约、轮询退避、终态分支判定与文案。不依赖 React / fetch。
 */

/** 技术内容审核（PRD §5.2.5）的一条结果；与 lib/api 的 ReviewIssue 同构（避免循环依赖这里单独声明）。 */
export interface AiReviewIssue {
  level: "error" | "warning" | "suggestion";
  code: string;
  message: string;
  shotIndex: number | null;
  quote: string | null;
  suggestion: string | null;
}

export type AiJobKind = "storyboard" | "ai_refine" | "tts";
export type AiJobStatus = "pending" | "running" | "succeeded" | "failed" | "cancelled";
export type AiJobErrorCode = "review_blocked" | "llm_error" | "tts_error" | "interrupted" | "internal_error" | null;

/** 任务明细里单个镜头（storyboard）的状态。 */
export type AiJobItemStatus = "pending" | "running" | "ok" | "error" | "skipped" | "cancelled";

export interface AiJobShotDetail {
  /** 后端契约字段名是 shot_id（与 shots 表主键同名），别按镜匹配时拿 undefined。 */
  shot_id: string;
  title: string;
  status: AiJobItemStatus;
  /** 校验重试次数（第 k/3 次）。 */
  attempts?: number;
}

/** POST /api/projects/{id}/ai-jobs 的请求体（Part B §2.3）；本 PR 只发起 storyboard。 */
export interface StartAiJobBody {
  kind: AiJobKind;
  confirm_review_errors?: boolean;
  regenerate?: boolean;
}

/** AiJobOut（设计 §4）：与 render-jobs 同构的任务状态。 */
export interface AiJob {
  id: string;
  project_id: string;
  kind: AiJobKind;
  status: AiJobStatus;
  progress: number;
  done: number;
  total: number;
  phase: string | null;
  current_step: string | null;
  shots: AiJobShotDetail[];
  /** ai_refine 的步骤明细（本 PR 不消费，字段按契约保留）。 */
  steps: { status: AiJobItemStatus; attempts?: number; score?: number }[];
  target_shot_id: string | null;
  /** 终态结构化结果：storyboard 的 review_blocked 放问题清单，其余 kind 各自同构。 */
  result: Record<string, unknown> | null;
  cancel_requested: boolean;
  error_code: AiJobErrorCode;
  error: string | null;
  /** 服务端按 started_at 计算的已耗时（秒）；两次轮询之间前端本地自增。 */
  elapsed_seconds: number;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

/** 任务处于进行中（顶栏任务行与禁用锁的依据；不看 kind，设计 §7）。 */
export function isJobActive(job: AiJob | null | undefined): boolean {
  return job !== null && job !== undefined && (job.status === "pending" || job.status === "running");
}

/** 轮询间隔：正常 2 秒；连续失败达到 3 次起改 10 秒退避（设计 §8）。 */
export const POLL_INTERVAL_MS = 2000;
export const POLL_BACKOFF_MS = 10000;
export const POLL_BACKOFF_THRESHOLD = 3;

export function pollIntervalMs(consecutiveFailures: number): number {
  return consecutiveFailures >= POLL_BACKOFF_THRESHOLD ? POLL_BACKOFF_MS : POLL_INTERVAL_MS;
}

/** 连接中断提示（退避期间显示一次）：任务在后台继续，别让用户以为进度丢了。 */
export const CONNECTION_LOST_NOTICE = "连接中断，任务仍在后台运行";

/** 已耗时格式化：不足一小时 mm:ss，超过后 h:mm:ss。 */
export function formatElapsed(totalSeconds: number): string {
  const seconds = Math.max(0, Math.floor(totalSeconds));
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = seconds % 60;
  const two = (n: number) => String(n).padStart(2, "0");
  return h > 0 ? `${h}:${two(m)}:${two(s)}` : `${two(m)}:${two(s)}`;
}

/** 顶栏 Badge 在任务进行中的文案，按 kind 区分（Badge 本身支持 label 覆盖）。 */
export const AI_JOB_RUNNING_LABELS: Record<AiJobKind, string> = {
  storyboard: "生成中",
  ai_refine: "优化中",
  tts: "配音中",
};

/** 取消按钮的文案，按 kind 区分（设计 Part B §6.1）。 */
export const AI_JOB_CANCEL_LABELS: Record<AiJobKind, string> = {
  storyboard: "取消生成",
  ai_refine: "取消优化",
  tts: "取消配音",
};

/**
 * 任务行的步骤文案：current_step 由后端按 kind 写好（如「生成分镜 3/8：标题（第 2/3 次校验重试）」），
 * 前端原样展示；还没写出来时（排队、阶段切换瞬间）按 kind 给默认文案。
 */
export function aiJobStepLabel(job: Pick<AiJob, "kind" | "status" | "current_step" | "phase">): string {
  if (job.current_step) return job.current_step;
  if (job.status === "pending") return "排队中…";
  return job.phase === "review" ? "正在内容审核…" : "正在准备…";
}

/**
 * storyboard 任务的终态分支（设计 §8 表）。非终态返回 null。
 * 问题清单取自 result.issues（契约 §B2.3：result = review_blocked 问题清单）。
 * 「已完成的 k 镜」按 shots 明细统计而不是 job.done：done 是进度单元（首次生成含审核步，
 * 比镜头数多 1），提示里的 k 指镜头。
 */
export type StoryboardOutcome =
  | { kind: "all_ok" }
  | { kind: "partial"; done: number; failed: number }
  | { kind: "review_blocked"; issues: AiReviewIssue[] }
  | { kind: "llm_error"; message: string | null; done: number }
  | { kind: "internal_error"; done: number }
  | { kind: "cancelled"; done: number }
  | { kind: "interrupted"; done: number };

function shotsOkCount(job: AiJob): number {
  return job.shots.filter((shot) => shot.status === "ok").length;
}

export function storyboardOutcome(job: AiJob): StoryboardOutcome | null {
  if (job.status === "succeeded") {
    const failed = job.shots.filter((shot) => shot.status === "error").length;
    return failed === 0 ? { kind: "all_ok" } : { kind: "partial", done: job.shots.length - failed, failed };
  }
  if (job.status === "cancelled") return { kind: "cancelled", done: shotsOkCount(job) };
  if (job.status === "failed") {
    if (job.error_code === "review_blocked") {
      const issues = (job.result?.issues as AiReviewIssue[] | undefined) ?? [];
      return { kind: "review_blocked", issues: Array.isArray(issues) ? issues : [] };
    }
    if (job.error_code === "interrupted") return { kind: "interrupted", done: shotsOkCount(job) };
    if (job.error_code === "internal_error") return { kind: "internal_error", done: shotsOkCount(job) };
    return { kind: "llm_error", message: job.error, done: shotsOkCount(job) };
  }
  return null;
}

/**
 * 终态提示文案（设计 §8）。review_blocked 弹审核弹窗不走这里，返回 null。
 * tone：全部成功用 success，其余都有遗留或异常，用 warning。
 */
export function storyboardTerminalNotice(outcome: StoryboardOutcome): { text: string; tone: "success" | "warning" } | null {
  switch (outcome.kind) {
    case "all_ok":
      return { text: "分镜生成完成", tone: "success" };
    case "partial":
      return { text: `${outcome.done} 镜完成，${outcome.failed} 镜未通过校验，可在检查器里重新生成`, tone: "warning" };
    case "cancelled":
      return { text: `已取消，已完成的 ${outcome.done} 镜已保存`, tone: "warning" };
    case "llm_error":
      return { text: `生成中断：${outcome.message ?? "AI 服务异常"}。已完成的 ${outcome.done} 镜已保存`, tone: "warning" };
    case "interrupted":
      return { text: `服务重启导致生成中断，已完成的 ${outcome.done} 镜已保存`, tone: "warning" };
    case "internal_error":
      return { text: "系统内部异常导致任务中止，已完成的镜头已保留，请重新发起", tone: "warning" };
    case "review_blocked":
      return null;
  }
}

/** 还没生成场景的镜头数（后端同口径：dsl_status 不是 ok 或没有场景），「继续生成（剩余 N 镜）」的 N。 */
export function remainingStoryboardCount(shots: { dsl_status: string; scene: unknown }[]): number {
  return shots.filter((shot) => shot.dsl_status !== "ok" || !shot.scene).length;
}
