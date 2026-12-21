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
