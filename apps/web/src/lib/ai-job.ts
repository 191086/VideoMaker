/**
 * AI 任务（长任务机制，设计文档 §4/§8 与 Part B §2.3）的纯逻辑：
 * 类型契约、轮询退避、终态分支判定与文案。不依赖 React / fetch。
 */
import { ttsResumeNotice } from "./job-labels.ts";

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

/** 任务明细里单个镜头（storyboard / tts）的状态。 */
export type AiJobItemStatus = "pending" | "running" | "ok" | "error" | "skipped" | "cancelled";

export interface AiJobShotDetail {
  /** 后端契约字段名是 shot_id（与 shots 表主键同名），别按镜匹配时拿 undefined。 */
  shot_id: string;
  title: string;
  status: AiJobItemStatus;
  /** 校验重试次数（第 k/3 次）。 */
  attempts?: number;
  /** tts：该镜进行到哪一步（合成 / 探测 / 补留白 / 上传），任务行步骤后缀。 */
  step?: string;
}

/** 任务明细里的一步（ai_refine）：固定次序 2R+1 步——初始评审 + 每轮修改、复评；修改步带 attempts，评审步带 score。 */
export interface AiJobStepDetail {
  status: AiJobItemStatus;
  attempts?: number;
  score?: number;
}

/** POST /api/projects/{id}/ai-jobs 的请求体（Part B §2.3），按 kind 取字段。 */
export interface StartAiJobBody {
  kind: AiJobKind;
  confirm_review_errors?: boolean;
  regenerate?: boolean;
  /** ai_refine：目标镜头（后端必填校验）。 */
  shot_id?: string;
  /** ai_refine：评审轮数上限（1~4，缺省 2）。 */
  max_rounds?: number;
  /** tts：missing 只配未配音镜头（缺省），all 整批重配。 */
  mode?: "missing" | "all";
  /** tts：指定镜头列表；voice / style / rate 沿用现有 TTSRequest 语义。 */
  shot_ids?: string[];
  voice?: string;
  style?: string;
  rate?: number;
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
  /** ai_refine 的步骤明细（2R+1 步；修改步带 attempts，评审步带 score）。 */
  steps: AiJobStepDetail[];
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

// ---------------------------------------------------------------------------
// ai_refine（Part B §2/§3/§6.2）：步骤文案、终态四分支与提示文案
// ---------------------------------------------------------------------------

/**
 * 步骤序号 → 阶段。steps[] 是固定次序的 2R+1 步（契约里没有阶段字段，按位置推导）：
 * 0 是初始评审，奇数位是第 (i+1)/2 轮修改，偶数位是第 i/2 轮复评。
 */
export function refineStepPhase(index: number): { round: number; kind: "initial" | "modify" | "review" } {
  if (index <= 0) return { round: 0, kind: "initial" };
  if (index % 2 === 1) return { round: (index + 1) / 2, kind: "modify" };
  return { round: index / 2, kind: "review" };
}

/** 当前最高分：评审步里的最大 score（采纳要求严格提分，最大值即最近采纳值）。 */
export function refineBestScore(steps: AiJobStepDetail[]): number | null {
  let best: number | null = null;
  for (const step of steps) {
    if (typeof step.score === "number" && (best === null || step.score > best)) best = step.score;
  }
  return best;
}

/** 校验重试上限（后端 llm_max_repair_attempts 的缺省值，文案分母用）。 */
export const MAX_REPAIR_ATTEMPTS = 3;

/**
 * ai_refine 进行中的阶段文案（不带标题前缀）：正在跑的一步；两步之间的空档落到最近
 * 一条**完成（ok）**的步骤——skipped / error 不是「当前阶段」，不回退到它们。steps 还
 * 没写出来时退回 current_step（去掉「AI 优化：」前缀避免与标题前缀重复）或通用文案。
 */
export function refinePhaseLabel(job: Pick<AiJob, "status" | "current_step" | "steps">): string {
  const steps = job.steps ?? [];
  if (steps.length === 0) {
    if (job.current_step) return job.current_step.replace(/^AI 优化[：:]\s*/, "");
    return job.status === "pending" ? "排队中…" : "正在准备…";
  }
  let index = steps.findIndex((step) => step.status === "running");
  if (index < 0) {
    for (let i = steps.length - 1; i >= 0; i -= 1) {
      if (steps[i].status === "ok") {
        index = i;
        break;
      }
    }
  }
  if (index < 0) index = 0;
  const phase = refineStepPhase(index);
  const phaseText =
    phase.kind === "initial" ? "初始评审" : phase.kind === "modify" ? `第 ${phase.round} 轮修改` : `第 ${phase.round} 轮复评`;
  const attempts = phase.kind === "modify" ? (steps[index]?.attempts ?? 0) : 0;
  const attemptText = attempts > 0 ? `（第 ${attempts}/${MAX_REPAIR_ATTEMPTS} 次校验重试）` : "";
  const best = refineBestScore(steps);
  const scoreText = best !== null ? ` · 当前最高 ${best} 分` : "";
  return `${phaseText}${attemptText}${scoreText}`;
}

/**
 * 任务行的步骤文案（Part B §6.1 / §6.3）：ai_refine 带「AI 优化「标题」：」前缀（标题
 * 取自目标镜头，工作台传入）；tts 按 shots[] 组装「配音 k/M：标题（步骤）」；其余 kind
 * 走通用文案。
 */
export function aiJobRowStepLabel(job: AiJob, targetTitle: string | null): string {
  if (job.kind === "ai_refine") {
    const title = targetTitle?.trim() || "当前分镜";
    return `AI 优化「${title}」：${refinePhaseLabel(job)}`;
  }
  if (job.kind === "tts") return ttsPhaseLabel(job);
  return aiJobStepLabel(job);
}

/**
 * ai_refine 的终态结构化结果（与 RefineOut 同构，Part B §2.3）。shot 只在「并入 / 补写」
 * 分支由工作台使用；与 lib/types 的 RefineResult 同形，这里单独声明以免纯模块依赖 React 侧类型。
 */
export interface RefineIssueData {
  severity: "major" | "minor";
  category: string;
  element_id: string | null;
  problem: string;
  suggestion: string;
}

export interface RefineRoundData {
  index: number;
  score_before: number;
  issues: RefineIssueData[];
  applied: boolean;
  note: string;
}

export interface RefineResultData {
  changed: boolean;
  initial_score: number;
  final_score: number;
  verdict: string;
  rounds: RefineRoundData[];
  remaining_issues: RefineIssueData[];
  shot?: unknown;
}

function asRefineResult(value: unknown): RefineResultData | null {
  if (value === null || typeof value !== "object") return null;
  const raw = value as Record<string, unknown>;
  if (typeof raw.changed !== "boolean" || typeof raw.initial_score !== "number" || typeof raw.final_score !== "number") {
    return null;
  }
  return {
    changed: raw.changed,
    initial_score: raw.initial_score,
    final_score: raw.final_score,
    verdict: typeof raw.verdict === "string" ? raw.verdict : "",
    rounds: Array.isArray(raw.rounds) ? (raw.rounds as RefineRoundData[]) : [],
    remaining_issues: Array.isArray(raw.remaining_issues) ? (raw.remaining_issues as RefineIssueData[]) : [],
    shot: raw.shot,
  };
}

/** 取消 / 失败但已有采纳轮（补写）的判定：result.changed，或 rounds 里有 applied 的轮。 */
function hasAdoptedRound(result: RefineResultData | null): boolean {
  if (result === null) return false;
  return result.changed || result.rounds.some((round) => round.applied === true);
}

/**
 * ai_refine 的终态分支（Part B §6.2 表）。非终态返回 null。
 * changed：succeeded 且采纳了修改；unchanged：succeeded 但画面保持原样（原因在 result）；
 * partial_kept：取消 / 失败但已有采纳轮（后端已补写最高分版本）；其余按 cancelled / failed / interrupted。
 */
export type RefineOutcome =
  | { kind: "changed"; result: RefineResultData }
  | { kind: "unchanged"; result: RefineResultData }
  | { kind: "partial_kept"; result: RefineResultData }
  | { kind: "cancelled" }
  | { kind: "failed"; message: string | null }
  | { kind: "interrupted" };

export function refineOutcome(job: AiJob): RefineOutcome | null {
  if (isJobActive(job)) return null;
  const result = asRefineResult(job.result);
  if (job.status === "succeeded") {
    if (result === null) return { kind: "failed", message: job.error ?? "任务完成但没有返回优化结果" };
    return result.changed ? { kind: "changed", result } : { kind: "unchanged", result };
  }
  if (job.error_code === "interrupted") return { kind: "interrupted" };
  if (hasAdoptedRound(result) && result !== null) return { kind: "partial_kept", result };
  if (job.status === "cancelled") return { kind: "cancelled" };
  return { kind: "failed", message: job.error };
}

/** 「已保留第 1 轮的优化：72 → 80 分」——取消 / 失败但有采纳轮时的提示（页签与顶栏共用）。 */
export function refineKeptNotice(result: RefineResultData): string {
  const first = result.rounds.find((round) => round.applied === true);
  const roundText = first ? `第 ${first.index} 轮` : "部分";
  return `已保留${roundText}的优化：${result.initial_score} → ${result.final_score} 分`;
}

/**
 * ai_refine 终态在页签里的横幅文案。changed / unchanged 由评分摘要（RefineSummary）呈现，
 * 不再叠横幅；partial_kept 的横幅同时用作顶栏提示。
 */
export function refineOutcomeBanner(outcome: RefineOutcome): { text: string; tone: "info" | "warning" | "error" } | null {
  switch (outcome.kind) {
    case "changed":
    case "unchanged":
      return null;
    case "partial_kept":
      return { text: refineKeptNotice(outcome.result), tone: "warning" };
    case "cancelled":
      return { text: "已取消，原场景未变", tone: "warning" };
    case "failed":
      return { text: `优化失败：${outcome.message ?? "AI 服务异常"}`, tone: "error" };
    case "interrupted":
      return { text: "服务重启导致优化中断，原场景未变；可重新发起，会从当前场景继续评审", tone: "warning" };
  }
}

// ---------------------------------------------------------------------------
// tts（Part B §2/§4/§6.3）：步骤文案、终态分支与提示文案
// ---------------------------------------------------------------------------

/** tts 终态结构化结果（Part B §2.3）：本次新配好 voiced 镜；total 是镜头口径；failed_shot 标记失败镜。 */
export interface TtsJobResult {
  voiced: number;
  total: number;
  failed_shot: string | number | null;
}

function asTtsResult(value: unknown): TtsJobResult | null {
  if (value === null || typeof value !== "object") return null;
  const raw = value as Record<string, unknown>;
  if (typeof raw.voiced !== "number" || typeof raw.total !== "number") return null;
  return {
    voiced: raw.voiced,
    total: raw.total,
    failed_shot: typeof raw.failed_shot === "string" || typeof raw.failed_shot === "number" ? raw.failed_shot : null,
  };
}

/**
 * tts 的终态分支（Part B §6.3）。非终态返回 null。
 * voiced：正常完成且有新配音；all_already：没有待配镜头（mode=missing 下全部已配）；
 * partial：取消 / 失败 / 中断但本次已有新配音（续跑提示）；其余按 cancelled / failed / interrupted。
 */
export type TtsOutcome =
  | { kind: "voiced"; voiced: number }
  | { kind: "all_already" }
  | { kind: "partial"; voiced: number }
  | { kind: "cancelled" }
  | { kind: "failed"; message: string | null }
  | { kind: "interrupted" };

export function ttsOutcome(job: AiJob): TtsOutcome | null {
  if (isJobActive(job)) return null;
  const result = asTtsResult(job.result);
  const voiced = result?.voiced ?? 0;
  const total = result?.total ?? 0;
  if (job.status === "succeeded") {
    if (total === 0) return { kind: "all_already" };
    return voiced > 0 ? { kind: "voiced", voiced } : { kind: "failed", message: job.error ?? "任务完成但没有新配音" };
  }
  if (job.error_code === "interrupted") return voiced > 0 ? { kind: "partial", voiced } : { kind: "interrupted" };
  if (voiced > 0) return { kind: "partial", voiced };
  if (job.status === "cancelled") return { kind: "cancelled" };
  return { kind: "failed", message: job.error };
}

/**
 * tts 任务行的阶段文案（不带标题前缀，设计示例「配音 5/6：产品亮相（补留白）」）：
 * 正在跑的镜头带步骤后缀；两步之间的空档落到最近一条完成（ok）的镜头（skipped / error
 * 不是当前镜头）。shots 还没写出来时退回 current_step（去「配音：」前缀避免与整体文案
 * 重复）或通用文案。
 */
export function ttsPhaseLabel(job: Pick<AiJob, "status" | "current_step" | "shots">): string {
  const shots = job.shots ?? [];
  if (shots.length === 0) {
    if (job.current_step) return job.current_step.replace(/^配音[：:]\s*/, "");
    return job.status === "pending" ? "排队中…" : "正在准备…";
  }
  let index = shots.findIndex((shot) => shot.status === "running");
  if (index < 0) {
    for (let i = shots.length - 1; i >= 0; i -= 1) {
      if (shots[i].status === "ok") {
        index = i;
        break;
      }
    }
  }
  if (index < 0) index = 0;
  const shot = shots[index];
  const stepText = shot?.step ? `（${shot.step}）` : "";
  return `配音 ${index + 1}/${shots.length}：${shot?.title?.trim() || "分镜"}${stepText}`;
}

/**
 * tts 终态提示（Part B §6.3）：部分成功用续跑警示条（不弹错误横幅）；失败且无新配音
 * 只显示错误原因（后端写明第几镜）；没有待配镜头提示已全配。after 是刷新后的当前已配
 * 数，totalShots 是项目镜头总数（供续跑文案的覆盖口径）。
 */
export function ttsTerminalNotice(
  outcome: TtsOutcome,
  after: number,
  totalShots: number,
): { text: string; tone: "success" | "warning" } | null {
  switch (outcome.kind) {
    case "voiced":
      return { text: `配音完成，本次新配好 ${outcome.voiced} 镜。`, tone: "success" };
    case "all_already":
      return { text: "所有分镜都已有配音", tone: "success" };
    case "partial":
      return { text: ttsResumeNotice(outcome.voiced, after, totalShots), tone: "warning" };
    case "failed":
      return { text: `配音失败：${outcome.message ?? "AI 服务异常"}。当前共 ${after}/${totalShots} 镜有配音。`, tone: "warning" };
    case "cancelled":
      return { text: `已取消，本次没有新配音。当前共 ${after}/${totalShots} 镜有配音。`, tone: "warning" };
    case "interrupted":
      return { text: "服务重启导致配音中断；已配好的镜头保留，可再点「AI 配音」续跑剩余镜头。", tone: "warning" };
  }
}
