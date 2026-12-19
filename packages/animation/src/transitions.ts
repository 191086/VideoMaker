/**
 * 场景之间的转场（Scene DSL 的 `transition`）。
 *
 * 转场落在「进入的那一镜」上：第 k 镜的 transition 描述它怎样从第 k-1 镜进入，第一镜从黑场进入。
 * 成片在拼接时用 FFmpeg xfade 把相邻两镜叠化（app/core/transitions.py）；预览里一次只放一镜，
 * 所以只演「入场」这一半——新画面叠在黑底上做同一种运动。这里的方向与成片里的 xfade 一致
 * （以实际渲染为准）：fade 淡入；slide 从右侧滑入；wipe 从右侧揭开、揭开线向左移动。
 */

import type { CSSProperties } from "react";
import type { TransitionType } from "@videomaker/scene-dsl";

export interface SceneTransition {
  type: TransitionType;
  /** 叠化时长（秒）；0 或缺省时取该方式的默认时长。 */
  duration: number;
}

/** 各转场方式的默认时长（秒），与后端 TRANSITION_SECONDS 一致。 */
export const TRANSITION_DEFAULT_SECONDS: Record<Exclude<TransitionType, "none">, number> = {
  fade: 0.4,
  slide: 0.5,
  wipe: 0.5,
};

/** 转场实际持续的秒数；没有转场时为 0。 */
export function transitionSeconds(transition: SceneTransition | null | undefined): number {
  if (!transition || transition.type === "none") return 0;
  return transition.duration > 0 ? transition.duration : TRANSITION_DEFAULT_SECONDS[transition.type];
}

/** 入场进度 0~1；没有转场或已经演完时返回 null。 */
export function entranceProgress(transition: SceneTransition | null | undefined, time: number): number | null {
  const seconds = transitionSeconds(transition);
  if (seconds <= 0 || time >= seconds) return null;
  return Math.min(1, Math.max(0, time / seconds));
}

/**
 * 入场动效作用在包着整个场景的那一层上的样式（预览用）。
 * 成片里的叠化发生在两镜之间，单个分镜片段本身不带这些样式，所以 Remotion 渲染不调用它。
 */
export function entranceStyle(
  transition: SceneTransition | null | undefined,
  time: number,
): CSSProperties | null {
  const progress = entranceProgress(transition, time);
  if (progress === null || !transition) return null;
  // 还差多少百分比才完全入场；保留三位小数，避免浮点尾数进到样式字符串里。
  const remaining = `${((1 - progress) * 100).toFixed(3)}%`;
  switch (transition.type) {
    case "fade":
      return { opacity: progress };
    case "slide":
      return { transform: `translateX(${remaining})` };
    case "wipe":
      return { clipPath: `inset(0 0 0 ${remaining})` };
    default:
      return null;
  }
}
