import type {
  Asset,
  Brief,
  BriefExtraction,
  ComponentPackage,
  PaperExtraction,
  BriefField,
  FieldOrigin,
  InputKind,
  Plan,
  PlanSection,
  Project,
  ProjectDetail,
  RefineResult,
  RenderJob,
  SceneVersionSummary,
  Shot,
  TemplateInfo,
} from "./types";
import type { AiJob, StartAiJobBody } from "./ai-job";
import { networkError, parseApiError } from "./api-error";

/** 保存分镜的请求体：可编辑字段 + 撤销 / 重做 / 跳转历史时附带的说明。 */
export type ShotUpdateBody = Partial<
  Pick<Shot, "title" | "narration" | "visual" | "key_message" | "transition" | "duration" | "scene" | "subtitles">
> & {
  history_action?: "undo" | "redo" | "jump";
  history_label?: string;
};

/** 发布规格检查的结果（PRD §5.8.5）：按目标平台校验成片，problems 为空即通过。 */
export interface PublishSpecResult {
  platform: string;
  label: string;
  duration: number;
  width: number;
  height: number;
  bitrateMbps: number | null;
  problems: { code: string; message: string }[];
  copyWarnings: string[];
}

/** 导出前检查的一条结果（PRD §5.8.4）：error 建议先修、warning 自行取舍。 */
export interface ExportCheckIssue {
  level: "error" | "warning";
  code: string;
  message: string;
  shotId: string | null;
  shotTitle: string | null;
}

/** 技术内容审核（PRD §5.2.5）的一条结果：error 阻塞生成分镜，warning / suggestion 只提示。 */
export interface ReviewIssue {
  level: "error" | "warning" | "suggestion";
  code: string;
  message: string;
  shotIndex: number | null;
  quote: string | null;
  suggestion: string | null;
}

/** 配音的发声参数（PRD §5.7.1）：风格是一组缺省值，音色与语速可以单独覆盖它。 */
export interface TTSOptions {
  voice?: string;
  style?: string;
  /** 语速的百分比偏移（-50 ~ 50）。 */
  rate?: number;
}

export const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export { ApiError, describeError } from "./api-error";
export { assetUsagesOf, friendlyMessage, reviewIssuesOf } from "./api-error";
export type { AiJob, AiJobKind, StartAiJobBody } from "./ai-job";

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...(init.headers ?? {}) },
    });
  } catch (error) {
    throw networkError(API_BASE, error instanceof Error ? error.message : String(error));
  }
  if (!response.ok) {
    throw parseApiError(response.status, response.statusText, await response.json().catch(() => undefined));
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

/**
 * 上传走 multipart：Content-Type 由浏览器带边界生成，不能套 JSON 请求头。
 * 用 XHR 而不是 fetch，是为了拿到上传进度（视频上限 200MB，没有进度会像卡死）。
 */
function upload<T>(path: string, form: FormData, onProgress?: (ratio: number) => void): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${API_BASE}${path}`);
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress?.(Math.min(1, event.loaded / event.total));
    };
    xhr.onload = () => {
      // 网关返回的 HTML 错误页不是 JSON：解析失败按「没有响应体」处理，别让异常留在回调里、Promise 悬着。
      let body: unknown;
      try {
        body = xhr.responseText ? JSON.parse(xhr.responseText) : undefined;
      } catch {
        body = undefined;
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(body as T);
      else reject(parseApiError(xhr.status, xhr.statusText, body));
    };
    xhr.onerror = () => reject(networkError(API_BASE, "请求被拒绝（网络或跨域）"));
    xhr.onabort = () => reject(networkError(API_BASE, "上传被取消"));
    xhr.send(form);
  });
}

const json = (body: unknown): RequestInit => ({ method: "POST", body: JSON.stringify(body) });

export const api = {
  listProjects: () => request<Project[]>("/api/projects"),
  getProject: (id: string) => request<ProjectDetail>(`/api/projects/${id}`),
  /** 内容模板（PRD §6）：内置 + 自定义。 */
  listTemplates: () => request<{ builtin: TemplateInfo[]; custom: TemplateInfo[] }>("/api/templates"),
  createTemplate: (body: { name: string; structure: string[]; hook?: string; hint?: string }) =>
    request<TemplateInfo>("/api/templates", json(body)),
  deleteTemplate: (key: string) =>
    request<void>(`/api/templates/${key.replace(/^custom:/, "")}`, { method: "DELETE" }),
  saveProjectTemplate: (id: string, name: string) =>
    request<TemplateInfo>(`/api/projects/${id}/save-template`, json({ name })),
  createProject: (body: {
    name?: string;
    topic?: string;
    audience?: string | null;
    /** 用户最初的输入与从中提取的创作要求（含各字段来源）。 */
    source_kind?: InputKind;
    source_content?: string;
    brief?: Brief;
    origins?: Record<BriefField, FieldOrigin>;
    template_key?: string;
    /** 叙事节拍模板（PRD 第三阶段）：谜题型 / 推导型 / 对比型。 */
    narrative_pattern?: string;
  }) =>
    request<Project>("/api/projects", { ...json(body), method: "POST" }),
  updateProject: (
    id: string,
    body: Partial<
      Pick<Project, "name" | "topic" | "audience" | "description" | "style_preset" | "subtitle_style" | "music" | "publish_copy" | "plan" | "brief" | "origins" | "narrative_pattern">
    >,
  ) => request<Project>(`/api/projects/${id}`, { ...json(body), method: "PATCH" }),
  // 从一段输入里提取创作要求：explicit 是用户已经填好的字段，AI 不覆盖它们。
  extractBrief: (body: { kind: InputKind; content: string; explicit?: Partial<Brief> }) =>
    request<BriefExtraction>("/api/projects/extract-brief", json(body)),
  // 项目分享（第四阶段）：导出分享包下载链接；导入把包文件读成 JSON 后 POST。
  shareExportUrl: (id: string) => `${API_BASE}/api/projects/${id}/share`,
  importSharePackage: async (file: File) => {
    const text = await file.text();
    const body = JSON.parse(text) as unknown;
    return request<{ project_id: string; name: string; missing_assets: { filename?: string }[]; hint: string }>(
      "/api/projects/import",
      json(body),
    );
  },
  // 组件分享（第四阶段）：导出下载链接；导入分享包（应用到工作区并跑契约检查）。
  componentShareUrl: (key: string) => `${API_BASE}/api/components/${key}/share`,
  importComponentPackage: (packageData: unknown) =>
    request<{ key: string; steps: string[]; audit_pass: boolean; audit?: string }>(
      "/api/components/import",
      json(packageData),
    ),
  // 自然语言自定义组件（第四阶段）：LLM 生成登记代码 → staging 检查（不写工作区）。
  // 检查通过返回分享包（package），用户点「应用到工作区」走 importComponentPackage 显式应用；
  // 工作区里的生成代码始终来自显式 apply，dev server 不会热加载未确认的代码。
  generateComponent: (instruction: string) =>
    request<{
      key: string;
      label: string;
      audit_pass: boolean;
      audit?: string;
      checks?: Record<string, boolean>;
      package?: ComponentPackage;
      attempts: number;
    }>("/api/components/generate", json({ instruction })),
  // 论文 PDF 解析（第三阶段）：上传 → Docling 提取正文 → 导演提取核心技术点进简报。不落库。
  extractPaper: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return upload<PaperExtraction>("/api/papers/extract", form);
  },
  // 带着视频脚本建的项目：把脚本原文整理成分镜（替换现有分镜）。
  importScript: (id: string) => request<ProjectDetail>(`/api/projects/${id}/import-script`, { method: "POST" }),
  deleteProject: (id: string) => request<void>(`/api/projects/${id}`, { method: "DELETE" }),
  duplicateProject: (id: string) => request<ProjectDetail>(`/api/projects/${id}/duplicate`, { method: "POST" }),

  // 不带 section 时生成完整策划；带 section 时只重新生成这一部分，其余保持不变。
  generatePlan: (id: string, body: { section?: PlanSection; target_duration?: number } = {}) =>
    request<Project>(`/api/projects/${id}/plan`, json(body)),
  generateScript: (id: string) => request<ProjectDetail>(`/api/projects/${id}/script`, { method: "POST" }),
  /** 技术内容审核（PRD §5.2.5）：审整份脚本，返回 error / warning / suggestion 分级问题。 */
  reviewProject: (id: string) =>
    request<{ issues: ReviewIssue[]; counts: { errors: number; warnings: number; suggestions: number }; llm_provider: string }>(
      `/api/projects/${id}/review`,
      { method: "POST" },
    ),
  // 生成分镜走后台任务（设计 §4）：202 返回任务状态，前端轮询；已有进行中任务时 409 job_already_running。
  startAiJob: (id: string, body: StartAiJobBody) => request<AiJob>(`/api/projects/${id}/ai-jobs`, json(body)),
  getAiJob: (jobId: string) => request<AiJob>(`/api/ai-jobs/${jobId}`),
  // 进页面恢复进度：没有任务时后端返回 204（request 得到 undefined），归一成 null。
  latestAiJob: async (id: string) => (await request<AiJob | undefined>(`/api/projects/${id}/ai-jobs/latest`)) ?? null,
  // 取消（幂等）：打到已结束的任务原样返回，不报错。
  cancelAiJob: (jobId: string) => request<AiJob>(`/api/ai-jobs/${jobId}/cancel`, { method: "POST" }),
  applyStyle: (id: string) => request<ProjectDetail>(`/api/projects/${id}/apply-style`, { method: "POST" }),
  /** 配音参数：都不传时各分镜沿用自己上次配音的取值。 */
  generateTTS: (id: string, options?: TTSOptions) =>
    request<ProjectDetail>(`/api/projects/${id}/tts`, json(options ?? {})),
  exportProject: (id: string) => request<RenderJob>(`/api/projects/${id}/export`, { method: "POST" }),
  /** 导出前检查（PRD §5.8.4）：静态问题逐镜列出。 */
  exportChecks: (id: string) =>
    request<{ issues: ExportCheckIssue[]; errors: number }>(`/api/projects/${id}/export-checks`),
  /** 单独渲染一个分镜成 MP4（PRD §5.8.2 场景预览）；产物按内容哈希缓存。 */
  renderShot: (id: string) => request<{ url: string; cached: boolean }>(`/api/shots/${id}/render`, { method: "POST" }),
  /** 从最后一次成片选帧做封面，可叠加标题（PRD §5.8.5）。 */
  setCover: (id: string, body: { time: number; title?: string }) =>
    request<Project>(`/api/projects/${id}/cover`, json(body)),
  /** AI 生成发布文案（标题 / 正文 / 话题标签），存到项目上供编辑。 */
  generatePublishCopy: (id: string) =>
    request<Project>(`/api/projects/${id}/publish-copy`, { method: "POST" }),
  /** 发布规格检查：按目标平台校验成片的时长 / 分辨率 / 码率。 */
  publishSpec: (id: string, platform: string) =>
    request<PublishSpecResult>(`/api/projects/${id}/publish-spec?platform=${platform}`),

  addShot: (projectId: string, body: { after_shot_id?: string | null }) =>
    request<Shot>(`/api/projects/${projectId}/shots`, { ...json(body), method: "POST" }),
  reorderShots: (projectId: string, order: string[]) =>
    request<ProjectDetail>(`/api/projects/${projectId}/shots/reorder`, json({ order })),
  updateShot: (id: string, body: ShotUpdateBody) =>
    request<Shot>(`/api/shots/${id}`, { ...json(body), method: "PATCH" }),
  deleteShot: (id: string) => request<void>(`/api/shots/${id}`, { method: "DELETE" }),
  // 镜头的结构操作（PRD §5.2.4）：都返回整个项目，分镜顺序以它为准。
  duplicateShot: (id: string) => request<ProjectDetail>(`/api/shots/${id}/duplicate`, { method: "POST" }),
  splitShot: (id: string, parts: string[]) =>
    request<ProjectDetail>(`/api/shots/${id}/split`, { ...json({ parts }), method: "POST" }),
  mergeShots: (projectId: string, shotIds: string[]) =>
    request<ProjectDetail>(`/api/projects/${projectId}/shots/merge`, { ...json({ shot_ids: shotIds }), method: "POST" }),
  // 只重新生成这一镜的场景；失败时后端保留上一版，返回 422 与校验问题。
  regenerateShot: (id: string) => request<Shot>(`/api/shots/${id}/regenerate`, { method: "POST" }),
  aiEditShot: (id: string, instruction: string) => request<Shot>(`/api/shots/${id}/ai-edit`, json({ instruction })),
  // 同步接口：渲染静帧 + 多轮评审修改，真实模型下需要几分钟到十几分钟。
  aiRefineShot: (id: string) => request<RefineResult>(`/api/shots/${id}/ai-refine`, json({})),
  ttsShot: (id: string, options?: TTSOptions) => request<Shot>(`/api/shots/${id}/tts`, json(options ?? {})),
  // 渲染（或从缓存取）场景里带 manim 的视频片段；参数没变的片段不会重复渲染。
  listShotVersions: (id: string) => request<SceneVersionSummary[]>(`/api/shots/${id}/versions`),
  restoreShotVersion: (id: string, version: number) =>
    request<Shot>(`/api/shots/${id}/versions/${version}/restore`, { method: "POST" }),
  renderShotMedia: (id: string) => request<Shot>(`/api/shots/${id}/render-media`, { method: "POST" }),

  // 素材库（项目级）：上传的图片 / 视频经 `media://` 引用进入场景，音频留给背景音乐。
  listAssets: (projectId: string) => request<Asset[]>(`/api/projects/${projectId}/assets`),
  uploadAsset: (projectId: string, file: File, onProgress?: (ratio: number) => void) => {
    const form = new FormData();
    form.append("file", file, file.name);
    return upload<Asset>(`/api/projects/${projectId}/assets`, form, onProgress);
  },
  deleteAsset: (id: string) => request<void>(`/api/assets/${id}`, { method: "DELETE" }),
  setAssetCover: (id: string) => request<Project>(`/api/assets/${id}/cover`, { method: "POST" }),

  getRenderJob: (id: string) => request<RenderJob>(`/api/render-jobs/${id}`),
  downloadUrl: (jobId: string) => `${API_BASE}/api/render-jobs/${jobId}/download`,
  audioUrl: (shotId: string) => `${API_BASE}/api/shots/${shotId}/audio?t=${Date.now()}`,
  /** 后端返回的相对媒体地址（如封面 cover_url）→ 可直接用于 <img> / background-image 的绝对地址。 */
  mediaUrl: (path: string) => `${API_BASE}${path}`,
};

export type { Plan };

export const mediaUrl = api.mediaUrl;
