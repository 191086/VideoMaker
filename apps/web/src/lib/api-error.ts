/**
 * 后端错误 → ApiError（纯逻辑，不依赖 fetch / DOM）。
 *
 * JSON 请求与 multipart 上传两条路径共用：后端的错误体是 `{detail: string | {message, issues?, ...}}`，
 * 字符串 detail 直接当说明，对象 detail 取 message / issues，其余字段原样放进 data
 * （例如删除素材被拒时引用它的分镜：409 的 `shots`）。
 */

import type { AssetUsage, SceneIssue } from "./types";
import type { ReviewIssue } from "./api";

export class ApiError extends Error {
  status: number;
  issues: SceneIssue[];
  /** 错误详情里除 message / issues 之外的附加数据。 */
  data: Record<string, unknown>;

  constructor(
    status: number,
    message: string,
    issues: SceneIssue[] = [],
    data: Record<string, unknown> = {},
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.issues = issues;
    this.data = data;
  }
}

/** status 为 0 表示请求根本没发出去（断网、跨域被拒）。 */
export function networkError(apiBase: string, reason: string): ApiError {
  return new ApiError(0, `无法连接后端 ${apiBase}：${reason}`);
}

/** 从响应状态与（已尝试解析的）响应体构造错误；body 不是 JSON 时按状态行给说明。 */
export function parseApiError(status: number, statusText: string, body: unknown): ApiError {
  let message = `${status} ${statusText}`;
  const issues: SceneIssue[] = [];
  const data: Record<string, unknown> = {};
  if (typeof body === "object" && body !== null && body !== undefined) {
    const detail = (body as { detail?: unknown }).detail;
    if (typeof detail === "string") {
      message = detail;
    } else if (typeof detail === "object" && detail !== null) {
      const { message: text, issues: list, ...rest } = detail as {
        message?: string;
        issues?: unknown;
        [key: string]: unknown;
      };
      message = text ?? message;
      if (Array.isArray(list)) issues.push(...(list as SceneIssue[]));
      Object.assign(data, rest);
    }
  }
  return new ApiError(status, message, issues, data);
}

/** 素材删除被拒（409）时仍在引用它的分镜；其它错误返回 null。 */
export function assetUsagesOf(error: unknown): AssetUsage[] | null {
  if (!(error instanceof ApiError) || error.status !== 409) return null;
  const shots = error.data.shots;
  return Array.isArray(shots) ? (shots as AssetUsage[]) : [];
}

/** 技术内容审核被拒（409，PRD §5.2.5）时的分级问题清单；其它错误返回 null。 */
export function reviewIssuesOf(error: unknown): ReviewIssue[] | null {
  if (!(error instanceof ApiError) || error.status !== 409) return null;
  return error.issues.length > 0 ? (error.issues as unknown as ReviewIssue[]) : null;
}

/** 给人看的错误说明：API 错误带上逐条的校验问题（场景 DSL 的 path / message），其余按 message。 */
export function describeError(error: unknown): string {
  if (error instanceof ApiError) {
    const lines = error.issues.map((issue) => `${issue.path}: ${issue.message}`);
    return [error.message, ...lines].join("\n");
  }
  return error instanceof Error ? error.message : String(error);
}

/** 常见底层异常的特征 → 一句话的中文说明；命中后原文挪到折叠 / title 里，不再整段亮给用户。 */
const FRIENDLY_PATTERNS: [RegExp, string][] = [
  [/edge-tts/i, "配音服务暂时不可用（超时或网络中断），请稍后重试。"],
  [/RemoteProtocolError|peer closed|incomplete chunked|ECONNRESET|ECONNREFUSED/i, "AI 服务连接中断，请稍后重试。"],
  [/timed?\s*out|TimeoutError|超时/i, "请求超时，请稍后重试。"],
  [/Failed to fetch|NetworkError|Load failed|无法连接后端/i, "网络连接失败，请检查网络或后端服务是否在运行。"],
  [/Too Many Requests|限流/i, "AI 服务限流中，请稍等片刻再重试。"],
  [/internal_error/i, "系统内部异常导致任务中止，已完成的镜头已保留，请重新发起。"],
];

/** 长任务契约（设计 §5.3）的 409 冲突码 → 一句话说明；detail 是 {code, job_id, kind}。 */
const JOB_CONFLICT_MESSAGES: Record<string, string> = {
  job_already_running: "已有任务进行中，可取消后再试。",
  project_job_running: "任务进行中，暂不能修改分镜。",
};

/**
 * 面向用户的错误文案：把含底层异常细节（英文堆栈、协议名）的部分换成一句话的中文说明。
 * 返回 detail 是原始全文，给 title / 展开详情用；未命中特征时原样返回。
 * 入参可以传 error 对象或已 descried 的字符串。优先级：任务冲突码（409 detail.code，契约里
 * 的结构化字段）→ 429 按状态码命中（不靠文本里恰好出现数字）→ 其余先按文本特征（5xx 的
 * 具体文案——配音、AI 连接中断——比通用兜底更可行动，不能被状态码吞掉），5xx 只在无文本
 * 特征时兜底成「服务暂时不可用」。
 */
export function friendlyMessage(error: unknown): { message: string; detail: string } {
  const text = (typeof error === "string" ? error : describeError(error)).trim();
  const isApiError = error instanceof ApiError;
  const conflictCode = isApiError && typeof error.data.code === "string" ? error.data.code : null;
  const conflictHit = conflictCode ? JOB_CONFLICT_MESSAGES[conflictCode] : undefined;
  if (conflictHit) {
    // 后端给了贴合场景的 message（如删除项目的 409）就优先用它；没有时才用映射兜底。
    const contextMessage = text && !text.startsWith("409 ") ? text : conflictHit;
    return { message: contextMessage, detail: text };
  }
  const status = isApiError ? error.status : 0;
  const patternHit = FRIENDLY_PATTERNS.find(([pattern]) => pattern.test(text))?.[1];
  const hit =
    status === 429
      ? "AI 服务限流中，请稍等片刻再重试。"
      : patternHit ?? (status >= 500 ? "后端服务暂时不可用，请稍后重试。" : null);
  if (!hit) return { message: text, detail: "" };
  return { message: hit, detail: text };
}
