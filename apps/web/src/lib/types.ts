import type { Scene, SceneLayout, StylePreset } from "@videomaker/scene-dsl";
import type { SubtitleCue, SubtitleStyle } from "@videomaker/animation";
import type { MusicData } from "@/lib/music";

/** 项目级字幕样式（PRD §5.7.2）：全部可选，缺省与没有样式时的渲染一致；颜色是令牌名或 #RRGGBB。 */
export type SubtitleStyleData = SubtitleStyle;

/** 项目级背景音乐（PRD §5.7.3），与后端 core.music 的存储形态一致。 */
export type { MusicData };

/** 内容模板（PRD §6）：内置七种 + 用户另存的自定义模板。 */
export interface TemplateInfo {
  key: string;
  label: string;
  structure: string[];
  hook: string | null;
  hint: string | null;
  use?: string | null;
  custom: boolean;
  created_at?: string | null;
}

/** 与 apps/api/app/schemas/api.py 的响应结构保持一致（snake_case）。 */

export interface WordCue {
  start: number;
  end: number;
  text: string;
}

export type ProjectStatus = "draft" | "planned" | "scripted" | "storyboarded" | "exported";

/** 视频结构里的一段。 */
export interface PlanOutlineItem {
  title: string;
  goal: string;
}

/**
 * 视频策划（PRD §5.2.2）。八项里的「目标受众」是项目字段（audience），其余七项在这里；
 * 后端读到旧策划时会补齐字段，所以这里的字段总是齐全的。
 */
export interface Plan {
  title: string;
  core_points: string[];
  narrative_logic: string;
  outline: PlanOutlineItem[];
  target_duration: number;
  visual_suggestions: string[];
  hook: string;
}

/** 可以单独让 AI 重新生成的策划部分。 */
export type PlanSection = "title" | "core_points" | "narrative_logic" | "outline" | "visual_suggestions" | "hook";

/** 镜头的入场转场（与 Scene DSL 的 transition.type 一致）。 */
export type TransitionType = "none" | "fade" | "slide" | "wipe";

/** 内容输入的类型（PRD §5.2.1）。PDF / 论文解析属于第三阶段。 */
export type InputKind = "topic" | "text" | "markdown" | "txt" | "script" | "formula" | "code" | "paper";

/** 创作要求：从用户输入里提取，用户显式给出的字段与 AI 推断的字段分开记录。 */
export interface Brief {
  topic: string;
  audience: string;
  /** 秒。 */
  target_duration: number;
  focus_points: string[];
  tone: string;
  aspect_ratio: string;
}

export type BriefField = keyof Brief;
/** explicit：用户给出或改过的；inferred：AI 推断或系统缺省的。 */
export type FieldOrigin = "explicit" | "inferred";

/** POST /api/projects/extract-brief 的结果：name 是建议的项目名。 */
export interface BriefExtraction {
  brief: Brief;
  origins: Record<BriefField, FieldOrigin>;
  name: string;
}

/** 论文 PDF 解析（PRD 第三阶段）：后端 Docling 提取正文 + 导演提取创作简报。 */
export interface PaperExtraction extends BriefExtraction {
  pages: number;
  text_chars: number;
  excerpt: string;
  llm_provider: string;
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
  /** 这个镜头要让观众记住的一个知识点（脚本字段）。 */
  key_message: string | null;
  /** 入场转场；手工新增的分镜没有，按「无」处理。 */
  transition: TransitionType | null;
  /** LLM 建议使用的元素类型（脚本的 animation_type）。 */
  components: string[] | null;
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
  /** 上次配音的声音风格（后端 VOICE_STYLES 的 key）；没选风格时为 null。 */
  voice_style: string | null;
  /** 上次配音的语速（归一化的百分比偏移，如 "+10%"）。 */
  voice_rate: string | null;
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
  /** 用户最初的输入的类型；没有带原始输入时为 null。原文不随列表下发，只在需要时从 brief 旁的接口取。 */
  source_kind: InputKind | null;
  /** 创作要求；老项目没有。 */
  brief: Brief | null;
  origins: Record<BriefField, FieldOrigin> | null;
  /** 项目级字幕样式（PRD §5.7.2）；没有设置过时为 null，渲染走缺省值。 */
  subtitle_style: SubtitleStyleData | null;
  /** 项目级背景音乐（PRD §5.7.3）；没有设置过时为 null。 */
  music: MusicData | null;
  /** 建项目时选的内容模板（PRD §6）：内置 key 或 "custom:<id>"。 */
  template_key: string | null;
  /** 叙事节拍模板（PRD 第三阶段）：谜题型 / 推导型 / 对比型。 */
  narrative_pattern: string | null;
  /** 发布文案（PRD §5.8.5）：AI 生成后可编辑；warnings 是极限词提醒。 */
  publish_copy: { title: string; description: string; hashtags: string[]; warnings?: string[] } | null;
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

/** 成片质量检测（PRD 第三阶段）：黑帧 / 静音 / 规格的问题清单与统计。 */
export interface VideoQc {
  problems: { level: "error" | "warning"; code: string; message: string; runs?: { start: number; end: number }[] }[];
  stats: { duration: number; video?: string | null; audio?: string | null; width?: number | null; height?: number | null; black_runs: number; silence_runs: number };
}

export interface RenderJob {
  id: string;
  project_id: string;
  status: RenderJobStatus;
  progress: number;
  current_step: string | null;
  error: string | null;
  qc: VideoQc | null;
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

/** 自定义组件分享包（第四阶段）：四个登记片段，可导出 / 导入 / 由 AI 生成后显式应用。 */
export interface ComponentPackage {
  key: string;
  label?: string;
  desc?: string;
  props_ts: string;
  python_props: string;
  component_tsx: string;
  catalog_props: string;
}
