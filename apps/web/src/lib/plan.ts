/**
 * 视频策划的纯逻辑（不依赖 React / DOM，也不依赖 workspace 包，便于 node:test 直接跑）：
 * 各部分的名称、局部重新生成后的合并、提交前的整理。
 * 整理规则与后端 app/core/plan.py 的 normalize_plan 同一口径：浏览器里先整理一遍，保存时不会被 422 拦下。
 */

import type { Plan, PlanSection } from "./types";

export const PLAN_SECTION_LABELS: Record<PlanSection, string> = {
  title: "视频标题",
  core_points: "核心观点",
  narrative_logic: "讲解逻辑",
  outline: "视频结构",
  visual_suggestions: "关键视觉演示建议",
  hook: "开场钩子",
};

export const MAX_LIST_ITEMS = 8;
export const MAX_OUTLINE_ITEMS = 12;
export const MIN_TARGET_DURATION = 10;
export const MAX_TARGET_DURATION = 600;
const ITEM_LENGTH = 200;

/** 空策划：还没有生成过时编辑器的起点（保存后端的缺省值）。 */
export const EMPTY_PLAN: Plan = {
  title: "",
  core_points: [],
  narrative_logic: "",
  outline: [],
  target_duration: 60,
  visual_suggestions: [],
  hook: "",
};

export function clampDuration(value: number): number {
  if (!Number.isFinite(value)) return 60;
  return Math.min(MAX_TARGET_DURATION, Math.max(MIN_TARGET_DURATION, Math.round(value)));
}

/** 重新生成某一部分：只替换这一部分，其余保持用户已经确认的内容。 */
export function mergeSection<T extends PlanSection>(plan: Plan, section: T, value: Plan[T]): Plan {
  return { ...plan, [section]: value };
}

/** 提交前整理：去掉空项与多余空白，截断超长内容，时长限制在合理范围。 */
export function sanitizePlan(plan: Plan): Plan {
  const lines = (items: string[]) =>
    items.map((item) => item.trim().slice(0, ITEM_LENGTH)).filter(Boolean).slice(0, MAX_LIST_ITEMS);
  return {
    title: plan.title.trim().slice(0, 120),
    core_points: lines(plan.core_points),
    // 多行字段保留换行与段落，只去掉首尾空白。
    narrative_logic: plan.narrative_logic.trim().slice(0, 2000),
    outline: plan.outline
      .map((item) => ({ title: item.title.trim().slice(0, 120), goal: item.goal.trim().slice(0, 400) }))
      .filter((item) => item.title)
      .slice(0, MAX_OUTLINE_ITEMS),
    target_duration: clampDuration(plan.target_duration),
    visual_suggestions: lines(plan.visual_suggestions),
    hook: plan.hook.trim().slice(0, 500),
  };
}

/** 草稿相对已保存的内容有没有实质变化：按整理后的内容比较，只多了首尾空白不算改动。 */
export function planDiffers(saved: Plan | null, draft: Plan): boolean {
  if (saved === null) return true;
  return JSON.stringify(sanitizePlan(saved)) !== JSON.stringify(sanitizePlan(draft));
}
