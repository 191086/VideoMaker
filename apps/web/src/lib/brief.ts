/**
 * 内容输入与创作要求的纯逻辑（PRD §5.2.1；不依赖 React / DOM / workspace 包，便于 node:test 直接跑）。
 * 后端 app/core/brief.py 是最终裁决，这里的类型、选项与缺省值与它保持一致。
 */

import type { Brief, BriefField, FieldOrigin, InputKind, Project } from "./types";

export type Origins = Record<BriefField, FieldOrigin>;

export interface InputKindInfo {
  value: InputKind;
  label: string;
  /** 输入框上方的说明。 */
  hint: string;
  placeholder: string;
  /** 选文件时接受的类型（Markdown / TXT）。 */
  accepts?: string;
  /** 这个类型不需要单独的内容框：内容就是主题本身。 */
  isTopic?: boolean;
  /** 这个类型选文件走后端解析端点（PDF 上传），不是把文件内容读进文本框。 */
  isPaper?: boolean;
}

export const INPUT_KINDS: InputKindInfo[] = [
  { value: "topic", label: "主题", hint: "一句话说清要讲什么", placeholder: "梯度下降", isTopic: true },
  { value: "text", label: "一段文字", hint: "把要求写成一段话", placeholder: "从零开始讲解 GAE，重点介绍数学推导和计算过程，制作一条 90 秒左右的抖音科普视频。" },
  { value: "markdown", label: "Markdown", hint: "粘贴或选择 .md 文件", placeholder: "# 标题\n\n- 要点一\n- 要点二", accepts: ".md,.markdown,text/markdown" },
  { value: "txt", label: "TXT", hint: "粘贴或选择 .txt 文件", placeholder: "把笔记或讲稿贴进来", accepts: ".txt,text/plain" },
  { value: "script", label: "已有脚本", hint: "现成的视频脚本：可以直接导入为分镜，不必让 AI 重写", placeholder: "大家好，今天讲……\n\n（一个段落一个镜头）" },
  { value: "formula", label: "公式", hint: "要讲清楚的数学公式", placeholder: "A_t = r_t + γV(s_{t+1}) − V(s_t)" },
  { value: "code", label: "代码", hint: "Python / PyTorch 代码", placeholder: "def gae(rewards, values, gamma=0.99):\n    ..." },
  { value: "paper", label: "论文 PDF", hint: "上传论文 PDF，AI 提取核心技术点进创作要求", placeholder: "上传后这里显示从论文里提取的正文", accepts: ".pdf,application/pdf", isPaper: true },
];

/** 表达方式：与后端 TONES 一致。 */
export const TONES = ["技术科普", "技术讲解", "实操教程", "深度解析"] as const;

/**
 * 渲染管线支持的输出比例（与后端 SUPPORTED_RATIOS 一致，来自设计令牌里登记的画幅）：
 * 竖屏 9:16（1080×1920）、横屏 16:9（1920×1080）。platforms 是 PRD §5.8.1 的导出预设对应的平台。
 */
export const SUPPORTED_RATIOS: { value: string; label: string; size: string; platforms: string }[] = [
  { value: "9:16", label: "9:16 竖屏", size: "1080 × 1920", platforms: "抖音 / 视频号 / 小红书" },
  { value: "16:9", label: "16:9 横屏", size: "1920 × 1080", platforms: "哔哩哔哩" },
];
export const DEFAULT_ASPECT_RATIO = SUPPORTED_RATIOS[0].value;

export function isSupportedRatio(value: string): boolean {
  return SUPPORTED_RATIOS.some((ratio) => ratio.value === value);
}

export const BRIEF_FIELD_LABELS: Record<BriefField, string> = {
  topic: "技术主题",
  audience: "目标受众",
  target_duration: "预计时长",
  focus_points: "内容重点",
  tone: "表达方式",
  aspect_ratio: "输出比例",
};

export const MAX_FOCUS_POINTS = 6;
export const MIN_TARGET_DURATION = 10;
export const MAX_TARGET_DURATION = 600;

export const ORIGIN_LABELS: Record<FieldOrigin, string> = {
  explicit: "你填写",
  inferred: "AI 推断",
};

export function emptyBrief(): Brief {
  return { topic: "", audience: "", target_duration: 60, focus_points: [], tone: TONES[0], aspect_ratio: DEFAULT_ASPECT_RATIO };
}

/**
 * 新建项目的创作要求初值：空表单，加上工作区设置里的默认比例与默认时长。
 * 这两项是用户在工作区选的，记为「你填写」：AI 提取不会把它们改成模型的缺省值；
 * 不认识或不支持的取值（比如设置里存过 1:1）不预填，交给提取与缺省值处理。
 */
export function initialBrief(
  defaults: { aspectRatio?: string | null; targetDuration?: string | null } | null | undefined,
  topic = "",
): { brief: Brief; origins: Origins } {
  const brief = emptyBrief();
  const origins = inferredOrigins();
  defaults ??= {};
  if (defaults.aspectRatio && isSupportedRatio(defaults.aspectRatio)) {
    brief.aspect_ratio = defaults.aspectRatio;
    origins.aspect_ratio = "explicit";
  }
  const duration = Number(defaults.targetDuration);
  if (defaults.targetDuration && Number.isFinite(duration) && duration > 0) {
    brief.target_duration = clampDuration(duration);
    origins.target_duration = "explicit";
  }
  if (topic) {
    brief.topic = topic;
    origins.topic = "explicit";
  }
  return { brief, origins };
}

/** 所有字段都记为推断：刚开始提取时的状态。 */
export function inferredOrigins(): Origins {
  return { topic: "inferred", audience: "inferred", target_duration: "inferred", focus_points: "inferred", tone: "inferred", aspect_ratio: "inferred" };
}

export function clampDuration(value: number): number {
  if (!Number.isFinite(value)) return 60;
  return Math.min(MAX_TARGET_DURATION, Math.max(MIN_TARGET_DURATION, Math.round(value)));
}

/** 用户改了某个字段：值以用户为准，来源记为「你填写」。 */
export function setBriefField<K extends BriefField>(
  brief: Brief,
  origins: Origins,
  field: K,
  value: Brief[K],
): { brief: Brief; origins: Origins } {
  return { brief: { ...brief, [field]: value }, origins: { ...origins, [field]: "explicit" } };
}

/** 提交给后端（提取时作为「用户已填」、建项目时作为创作要求）：去掉空项与多余空白，时长落在合理范围。 */
export function sanitizeBrief(brief: Brief): Brief {
  return {
    topic: brief.topic.trim().slice(0, 200),
    audience: brief.audience.trim().slice(0, 200),
    target_duration: clampDuration(brief.target_duration),
    focus_points: brief.focus_points.map((item) => item.trim().slice(0, 120)).filter(Boolean).slice(0, MAX_FOCUS_POINTS),
    tone: (TONES as readonly string[]).includes(brief.tone) ? brief.tone : TONES[0],
    aspect_ratio: isSupportedRatio(brief.aspect_ratio) ? brief.aspect_ratio : DEFAULT_ASPECT_RATIO,
  };
}

/** 提取时要交给后端的「用户已经填好的字段」：只有显式且非空的才算，免得模型的缺省值被当成用户的意思。 */
export function explicitFields(brief: Brief, origins: Origins): Partial<Brief> {
  const clean = sanitizeBrief(brief);
  const given: Partial<Brief> = {};
  (Object.keys(origins) as BriefField[]).forEach((field) => {
    const value = clean[field];
    const filled = Array.isArray(value) ? value.length > 0 : value !== "" && value !== undefined;
    if (origins[field] === "explicit" && filled) (given as Record<string, unknown>)[field] = value;
  });
  return given;
}

/**
 * 提取时交给后端的「用户已经填好的字段」与据此合并的来源。
 * 主题类型下「技术主题」框里写的就是输入本身（PRD §5.2.1：从一句话里提取出主题），
 * 不算用户定下的主题：AI 可以从中提取，否则整句话会原样留下。
 */
export function extractionInput(
  brief: Brief,
  origins: Origins,
  kind: InputKind,
): { origins: Origins; explicit: Partial<Brief> } {
  const effective = kind === "topic" ? { ...origins, topic: "inferred" as const } : origins;
  return { origins: effective, explicit: explicitFields(brief, effective) };
}

/** 提取结果的合并规则：用户已经填了的字段保留原值与「你填写」，其余采用 AI 的推断。 */
export function mergeExtraction(
  current: Brief,
  origins: Origins,
  extracted: Brief,
  extractedOrigins: Origins,
): { brief: Brief; origins: Origins } {
  const given = explicitFields(current, origins);
  const brief = { ...extracted, ...given } as Brief;
  const merged = { ...extractedOrigins } as Origins;
  (Object.keys(given) as BriefField[]).forEach((field) => {
    merged[field] = "explicit";
  });
  return { brief, origins: merged };
}

/** 策划弹窗里可改的那部分创作要求：表达方式与内容重点存在项目的 brief 里；受众与时长是项目 / 策划字段，各有自己的输入框，这里只记它们的来源。 */
export interface BriefDraft {
  tone: string;
  focus_points: string[];
  origins: Origins;
}

/** 项目当前的创作要求。老项目没有记录：按缺省值补齐，主题与受众是用户建项目时给的，记为显式。 */
export function briefDraftOf(project: Pick<Project, "brief" | "origins" | "audience">): BriefDraft {
  return {
    tone: project.brief?.tone ?? TONES[0],
    focus_points: project.brief?.focus_points ?? [],
    origins: project.origins ?? { ...inferredOrigins(), topic: "explicit", audience: project.audience ? "explicit" : "inferred" },
  };
}

/** 草稿相对已保存的内容有没有实质变化：内容重点按整理后的比较（只多了空项或首尾空白不算改动），来源变了也算。 */
export function briefDiffers(saved: BriefDraft, draft: BriefDraft): boolean {
  const pick = (value: BriefDraft) => [value.tone, value.focus_points.map((item) => item.trim()).filter(Boolean), value.origins];
  return JSON.stringify(pick(saved)) !== JSON.stringify(pick(draft));
}

/** 把文件读成文字（Markdown / TXT 在浏览器里读，不上传）。 */
export function readFileAsText(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result ?? ""));
    reader.onerror = () => reject(new Error(`读取文件失败：${file.name}`));
    reader.readAsText(file);
  });
}
