import type { EasingType, SceneAnimation } from "@videomaker/scene-dsl";

/**
 * 时间与插值工具。所有动画都是 time 的纯函数（单位：秒），
 * 这样画布预览与成片渲染才能由同一条时间轴得到可复现的结果（PRD §5.5.3 #10）。
 */

export const clamp = (value: number, min: number, max: number): number =>
  Math.min(max, Math.max(min, value));

export const clamp01 = (value: number): number => clamp(value, 0, 1);

/** 动画在 time 时刻的线性进度：start 之前为 0，end 之后为 1。 */
export const rawProgress = (time: number, start: number, end: number): number =>
  clamp01((time - start) / Math.max(end - start, 1e-6));

export const lerp = (from: number, to: number, t: number): number => from + (to - from) * t;

const EASING_FUNCTIONS: Record<EasingType, (t: number) => number> = {
  linear: (t) => t,
  ease_in: (t) => t * t,
  ease_out: (t) => 1 - (1 - t) ** 2,
  ease_in_out: (t) => (t < 0.5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2),
};

export const applyEasing = (t: number, easing: EasingType): number => EASING_FUNCTIONS[easing](t);

/** 应用缓动后的动画进度。 */
export const progressOf = (
  time: number,
  anim: Pick<SceneAnimation, "start" | "end" | "easing">,
): number => applyEasing(rawProgress(time, anim.start, anim.end), anim.easing);
