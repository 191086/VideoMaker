import type { Scene, SceneLayout, StylePreset } from "@videomaker/scene-dsl";
import type { SubtitleCue } from "@videomaker/animation";

/** 与 apps/api/app/schemas/api.py 的响应结构保持一致（snake_case）。 */

export interface WordCue {
  start: number;
  end: number;
  text: string;
}

export type ProjectStatus = "draft" | "planned" | "scripted" | "storyboarded" | "exported";

export interface Plan {
  title: string;
  core_points: string[];
  outline: { title: string; goal: string }[];
  target_duration: number;
}

export interface SceneIssue {
  path: string;
  message: string;
}

export type AssetKind = "image" | "video" | "audio";

/** 项目素材：图片 / 视频 / 音频。src 是写进场景 image / video 元素的媒体引用（`media://<key>`）。 */
export interface Asset {
  id: string;
  project_id: string;
  kind: AssetKind;
  name: string;
  src: string;
  /** 缩略图的相对地址（相对 API 根，经 api.mediaUrl 解析）；音频与生成失败时为 null。 */
  thumb_url: string | null;
  content_type: string;
  size: number;
  width: number | null;
  height: number | null;
  /** 时长（秒），仅音视频。 */
  duration: number | null;
  created_at: string;
}

/** 素材仍被分镜引用时，删除请求（409）里附带的一条引用。 */
export interface AssetUsage {
  id: string;
  title: string;
  order: number;
}

export interface Shot {
  id: string;
  project_id: string;
  order_index: number;
  title: string;
  narration: string;
  visual: string;
  duration: number;
  scene: Scene | null;
  layout: SceneLayout | null;
  locked_elements: string[] | null;
  scene_version: number;
  dsl_status: "none" | "ok" | "error";
  dsl_errors: SceneIssue[] | null;
  has_audio: boolean;
  audio_duration: number | null;
  voice: string | null;
  subtitles: SubtitleCue[] | null;
  narration_cues: WordCue[] | null;
  updated_at: string;
}

export interface Project {
  id: string;
  name: string;
  topic: string;
  audience: string | null;
  status: ProjectStatus;
  plan: Plan | null;
  llm_provider: string;
  style_preset: StylePreset | null;
  /** 项目描述、全部分镜总时长（秒）、画幅比例（如 9:16）。 */
  description: string | null;
  duration: number;
  aspect_ratio: string;
  /** 封面图的相对地址（相对 API 根），经 api.mediaUrl 解析；没有封面时为 null。 */
  cover_url: string | null;
  created_at: string;
  updated_at: string;
}

export interface ProjectDetail extends Project {
  shots: Shot[];
}

/** 分镜的版本快照（列表不带场景，详情才带），与 apps/api/app/schemas/api.py 的 SceneVersionOut 一致。 */
export interface SceneVersionSummary {
  version: number;
  source: string;
  source_label: string;
  note: string | null;
  created_at: string;
  element_count: number;
  layout: SceneLayout | null;
  scene: Scene | null;
}

export type RenderJobStatus = "pending" | "running" | "succeeded" | "failed";

export interface RenderJob {
  id: string;
  project_id: string;
  status: RenderJobStatus;
  progress: number;
  current_step: string | null;
  error: string | null;
  created_at: string;
  finished_at: string | null;
}

/** 视觉自检回路（AI 优化这一镜），与 apps/api/app/schemas/api.py 的 RefineOut 保持一致。 */
export interface RefineIssue {
  severity: "major" | "minor";
  category: string;
  element_id: string | null;
  problem: string;
  suggestion: string;
}

export interface RefineRound {
  index: number;
  score_before: number;
  issues: RefineIssue[];
  applied: boolean;
  note: string;
}

export interface RefineResult {
  shot: Shot;
  changed: boolean;
  initial_score: number;
  final_score: number;
  verdict: string;
  rounds: RefineRound[];
  remaining_issues: RefineIssue[];
}
