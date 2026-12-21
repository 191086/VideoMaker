/**
 * 画布缩放的纯逻辑（不依赖 React，便于 node:test 直接跑）。
 * 100% 表示画布恰好放进预览区（「适应窗口」），其它比例都相对这个适应尺寸。
 */

export const ZOOM_STEPS = [0.25, 0.33, 0.5, 0.67, 0.75, 1, 1.25, 1.5, 2, 2.5, 3, 4];
export const MIN_ZOOM = ZOOM_STEPS[0] as number;
export const MAX_ZOOM = ZOOM_STEPS[ZOOM_STEPS.length - 1] as number;
/** 滚轮每单位 deltaY 的缩放强度：普通滚轮一格（deltaY ≈ 100）约放大 / 缩小 15%。 */
export const WHEEL_SENSITIVITY = 0.0015;

/** 按百分比取整：连续缩放不会拖出一长串小数，显示与按钮的禁用判断都用它。 */
export function roundZoom(value: number): number {
  return Math.round(value * 100) / 100;
}

/** 按档位缩放一档；已经在这个方向的最外档时不变。 */
export function stepZoom(current: number, direction: 1 | -1): number {
  if (direction > 0) return ZOOM_STEPS.find((step) => step > current + 1e-6) ?? MAX_ZOOM;
  return [...ZOOM_STEPS].reverse().find((step) => step < current - 1e-6) ?? MIN_ZOOM;
}

/** Ctrl / ⌘ + 滚轮（触控板双指捏合同样带 ctrlKey）：连续缩放，同样的滚动距离放大与缩小互为倒数。 */
export function wheelZoom(current: number, deltaY: number): number {
  return roundZoom(Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, current * Math.exp(-deltaY * WHEEL_SENSITIVITY))));
}

/** 画布适配预览区的缩放倍率（画布像素 → 屏幕像素）；预览区还没量出来时为 0。 */
export function fitScale(viewport: { width: number; height: number }, canvas: { width: number; height: number }): number {
  if (!(viewport.width > 0) || !(viewport.height > 0)) return 0;
  return Math.min(viewport.width / canvas.width, viewport.height / canvas.height);
}

/**
 * 缩放后让光标下的那个画布点留在原处：返回新的滚动位置。
 * offset 是光标相对（去掉内边距的）可视区域左上角的位置，previous / next 是缩放前后的倍率。
 */
export function anchoredScroll(
  scroll: { left: number; top: number },
  offset: { x: number; y: number },
  previous: number,
  next: number,
): { left: number; top: number } {
  const ratio = previous > 0 ? next / previous : 1;
  return {
    left: (scroll.left + offset.x) * ratio - offset.x,
    top: (scroll.top + offset.y) * ratio - offset.y,
  };
}
