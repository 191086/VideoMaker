import type {
  Plan,
  Project,
  ProjectDetail,
  RefineResult,
  RenderJob,
  SceneIssue,
  SceneVersionSummary,
  Shot,
} from "./types";

/** 保存分镜的请求体：可编辑字段 + 撤销 / 重做 / 跳转历史时附带的说明。 */
export type ShotUpdateBody = Partial<Pick<Shot, "title" | "narration" | "visual" | "duration" | "scene" | "subtitles">> & {
  history_action?: "undo" | "redo" | "jump";
  history_label?: string;
};

export const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export class ApiError extends Error {
  status: number;
  issues: SceneIssue[];

  constructor(status: number, message: string, issues: SceneIssue[] = []) {
    super(message);
    this.status = status;
    this.issues = issues;
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...(init.headers ?? {}) },
    });
  } catch (error) {
    throw new ApiError(0, `无法连接后端 ${API_BASE}：${error instanceof Error ? error.message : String(error)}`);
  }
  if (!response.ok) {
    let message = `${response.status} ${response.statusText}`;
    const issues: SceneIssue[] = [];
    try {
      const body = await response.json();
      const detail = body?.detail;
      if (typeof detail === "string") message = detail;
      else if (detail && typeof detail === "object") {
        message = detail.message ?? message;
        if (Array.isArray(detail.issues)) issues.push(...(detail.issues as SceneIssue[]));
      }
    } catch {
      // 非 JSON 错误体，保留默认信息
    }
    throw new ApiError(response.status, message, issues);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

const json = (body: unknown): RequestInit => ({ method: "POST", body: JSON.stringify(body) });

export const api = {
  listProjects: () => request<Project[]>("/api/projects"),
  getProject: (id: string) => request<ProjectDetail>(`/api/projects/${id}`),
  createProject: (body: { name: string; topic: string; audience?: string | null }) =>
    request<Project>("/api/projects", { ...json(body), method: "POST" }),
  updateProject: (id: string, body: Partial<Pick<Project, "name" | "topic" | "audience" | "style_preset">>) =>
    request<Project>(`/api/projects/${id}`, { ...json(body), method: "PATCH" }),
  deleteProject: (id: string) => request<void>(`/api/projects/${id}`, { method: "DELETE" }),
  duplicateProject: (id: string) => request<ProjectDetail>(`/api/projects/${id}/duplicate`, { method: "POST" }),

  generatePlan: (id: string) => request<Project>(`/api/projects/${id}/plan`, { method: "POST" }),
  generateScript: (id: string) => request<ProjectDetail>(`/api/projects/${id}/script`, { method: "POST" }),
  generateStoryboard: (id: string, regenerate = false) =>
    request<ProjectDetail>(`/api/projects/${id}/storyboard`, json({ regenerate })),
  applyStyle: (id: string) => request<ProjectDetail>(`/api/projects/${id}/apply-style`, { method: "POST" }),
  generateTTS: (id: string, voice?: string) => request<ProjectDetail>(`/api/projects/${id}/tts`, json(voice ? { voice } : {})),
  exportProject: (id: string) => request<RenderJob>(`/api/projects/${id}/export`, { method: "POST" }),

  addShot: (projectId: string, body: { after_shot_id?: string | null }) =>
    request<Shot>(`/api/projects/${projectId}/shots`, { ...json(body), method: "POST" }),
  reorderShots: (projectId: string, order: string[]) =>
    request<ProjectDetail>(`/api/projects/${projectId}/shots/reorder`, json({ order })),
  updateShot: (id: string, body: ShotUpdateBody) =>
    request<Shot>(`/api/shots/${id}`, { ...json(body), method: "PATCH" }),
  deleteShot: (id: string) => request<void>(`/api/shots/${id}`, { method: "DELETE" }),
  aiEditShot: (id: string, instruction: string) => request<Shot>(`/api/shots/${id}/ai-edit`, json({ instruction })),
  // 同步接口：渲染静帧 + 多轮评审修改，真实模型下需要几分钟到十几分钟。
  aiRefineShot: (id: string) => request<RefineResult>(`/api/shots/${id}/ai-refine`, json({})),
  ttsShot: (id: string, voice?: string) => request<Shot>(`/api/shots/${id}/tts`, json(voice ? { voice } : {})),
  // 渲染（或从缓存取）场景里带 manim 的视频片段；参数没变的片段不会重复渲染。
  listShotVersions: (id: string) => request<SceneVersionSummary[]>(`/api/shots/${id}/versions`),
  restoreShotVersion: (id: string, version: number) =>
    request<Shot>(`/api/shots/${id}/versions/${version}/restore`, { method: "POST" }),
  renderShotMedia: (id: string) => request<Shot>(`/api/shots/${id}/render-media`, { method: "POST" }),

  getRenderJob: (id: string) => request<RenderJob>(`/api/render-jobs/${id}`),
  downloadUrl: (jobId: string) => `${API_BASE}/api/render-jobs/${jobId}/download`,
  audioUrl: (shotId: string) => `${API_BASE}/api/shots/${shotId}/audio?t=${Date.now()}`,
  /** 后端返回的相对媒体地址（如封面 cover_url）→ 可直接用于 <img> / background-image 的绝对地址。 */
  mediaUrl: (path: string) => `${API_BASE}${path}`,
};

export type { Plan };

export const mediaUrl = api.mediaUrl;
