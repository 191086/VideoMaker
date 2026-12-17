import type { SceneAnimation, SceneElement } from "@videomaker/scene-dsl";
import { lerp, progressOf, rawProgress } from "./timing";

/** 元素在某一时刻的渲染状态，由元素初始 props 与作用于它的全部动画推导得出。 */
export interface ElementState {
  x: number;
  y: number;
  scale: number;
  opacity: number;
  /** 0~1 的高亮强度。 */
  highlight: number;
  /** 线条绘制进度：1 表示完全绘制（没有 draw 动画时恒为 1）。 */
  draw: number;
  /** text_change 动画在当前时刻的文本；没有则为 undefined。 */
  text?: string;
}

/**
 * 根据动画定义计算元素在 `time` 时刻的状态。纯函数，不依赖任何运行时环境。
 *
 * 动画按 start 升序处理，move/scale 从「当前状态」出发插值，
 * 因此首尾相接的多个 move 可以链式衔接；重叠的动画以后开始者为准（近似）。
 */
export function resolveElementState(
  element: SceneElement,
  animations: SceneAnimation[],
  time: number,
): ElementState {
  const { props } = element;
  const baseOpacity = props.opacity ?? 1;

  let x = props.x;
  let y = props.y;
  let scale = 1;
  let opacity = baseOpacity;
  let highlight = 0;
  let draw = 1;
  let text: string | undefined;

  const sorted = [...animations].sort((a, b) => a.start - b.start);

  for (const anim of sorted) {
    if (time < anim.start) {
      // 尚未开始的入场动画意味着元素此刻应处于「未出现」状态。
      if (anim.type === "fade_in") opacity = 0;
      if (anim.type === "draw") draw = 0;
      continue;
    }

    const p = progressOf(time, anim);

    switch (anim.type) {
      case "move": {
        x = lerp(x, anim.to.x, p);
        y = lerp(y, anim.to.y, p);
        break;
      }
      case "scale": {
        scale = lerp(1, anim.to.scale, p);
        break;
      }
      case "fade_in": {
        opacity = lerp(0, baseOpacity, p);
        break;
      }
      case "fade_out": {
        opacity = lerp(baseOpacity, 0, p);
        break;
      }
      case "highlight": {
        // 在 [start, end] 窗口内以正弦曲线淡入淡出。
        highlight = Math.max(highlight, Math.sin(Math.PI * rawProgress(time, anim.start, anim.end)));
        break;
      }
      case "draw": {
        draw = p;
        break;
      }
      case "text_change": {
        const steps = [...anim.steps].sort((a, b) => a.time - b.time).filter((s) => s.time <= time);
        if (steps.length > 0) text = steps[steps.length - 1].text;
        break;
      }
    }
  }

  return { x, y, scale, opacity, highlight, draw, text };
}
