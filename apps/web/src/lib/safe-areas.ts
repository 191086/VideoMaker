/**
 * 安全区预设（PRD §7.3）：各目标平台的 UI 遮挡参考（仅预览参考线用，不进成片）。
 * 比例是相对画布的 0~1：top 是顶部遮挡下缘，bottom 是底部遮挡上缘，left / right 是左右边距。
 * 平台 UI 遮挡范围以平台最新规范为准；用户可以自定义这四个比例。
 */

export type SafeAreaPresetKey = "douyin" | "wechat-channels" | "bilibili" | "custom";

export interface SafeAreaRatios {
  top: number;
  bottom: number;
  left: number;
  right: number;
}

export interface SafeAreaPreset {
  key: SafeAreaPresetKey;
  label: string;
  hint: string;
  /** portrait / landscape 各有一组参考值（横屏的遮挡与竖屏不同）。 */
  portrait: SafeAreaRatios;
  landscape: SafeAreaRatios;
}

export const SAFE_AREA_PRESETS: Record<SafeAreaPresetKey, SafeAreaPreset> = {
  douyin: {
    key: "douyin",
    label: "抖音",
    // hint 会拼进下拉选项文案，保持短（设置页与工作台的下拉都不宽，长文案会被截断）。
    hint: "上下遮挡较多",
    portrait: { top: 0.12, bottom: 0.855, left: 0.05, right: 0.05 },
    landscape: { top: 0.08, bottom: 0.9, left: 0.06, right: 0.06 },
  },
  "wechat-channels": {
    key: "wechat-channels",
    label: "微信视频号",
    hint: "底部遮挡强",
    portrait: { top: 0.1, bottom: 0.82, left: 0.05, right: 0.05 },
    landscape: { top: 0.08, bottom: 0.88, left: 0.06, right: 0.06 },
  },
  bilibili: {
    key: "bilibili",
    label: "哔哩哔哩",
    hint: "横屏，遮挡较小",
    portrait: { top: 0.08, bottom: 0.88, left: 0.05, right: 0.05 },
    landscape: { top: 0.06, bottom: 0.92, left: 0.05, right: 0.05 },
  },
  custom: {
    key: "custom",
    label: "自定义",
    hint: "自定四边比例",
    portrait: { top: 0.12, bottom: 0.855, left: 0.05, right: 0.05 },
    landscape: { top: 0.08, bottom: 0.9, left: 0.06, right: 0.06 },
  },
};

/** 钳到 0~1，且保证 top < bottom（参考线矩形才成立）。 */
export function normalizeRatios(ratios: SafeAreaRatios): SafeAreaRatios {
  const clamp = (value: number) => Math.round(Math.max(0, Math.min(1, Number.isFinite(value) ? value : 0)) * 1000) / 1000;
  let { top, bottom } = {
    top: clamp(ratios.top),
    bottom: clamp(ratios.bottom),
  };
  const left = clamp(ratios.left);
  const right = clamp(ratios.right);
  if (bottom - top < 0.2) {
    const middle = (top + bottom) / 2;
    top = Math.max(0, middle - 0.1);
    bottom = Math.min(1, Math.max(top + 0.2, middle + 0.1));
  }
  return { top, bottom, left, right };
}

/** 预设（或自定义值）在给定画布上的参考矩形：遮挡阴影与安全框的画布坐标。 */
export function guideRect(
  canvas: { width: number; height: number },
  presetKey: SafeAreaPresetKey,
  custom: SafeAreaRatios | undefined,
): SafeAreaRatios {
  const preset = SAFE_AREA_PRESETS[presetKey] ?? SAFE_AREA_PRESETS.douyin;
  const portrait = canvas.height >= canvas.width;
  const base = portrait ? preset.portrait : preset.landscape;
  return normalizeRatios(presetKey === "custom" && custom ? { ...base, ...custom } : base);
}
