import assert from "node:assert/strict";
import { test } from "node:test";
import { guideRect, normalizeRatios, SAFE_AREA_PRESETS } from "./safe-areas.ts";

test("内置平台安全区预设：竖屏与横屏各一组，抖音底部遮挡最深", () => {
  assert.deepEqual(Object.keys(SAFE_AREA_PRESETS), ["douyin", "wechat-channels", "bilibili", "custom"]);
  // 抖音竖屏底部操作栏遮挡最深（底部上缘最小）。
  const bottoms = Object.values(SAFE_AREA_PRESETS).map((preset) => preset.portrait.bottom);
  assert.equal(Math.min(...bottoms), SAFE_AREA_PRESETS["wechat-channels"].portrait.bottom);
  assert.equal(SAFE_AREA_PRESETS.douyin.portrait.bottom, 0.855);
});

test("参考矩形按画幅取对应预设的比例", () => {
  const portrait = { width: 1080, height: 1920 };
  assert.deepEqual(guideRect(portrait, "douyin", undefined), { top: 0.12, bottom: 0.855, left: 0.05, right: 0.05 });
  const landscape = { width: 1920, height: 1080 };
  assert.deepEqual(guideRect(landscape, "douyin", undefined).bottom, 0.9);
  // 自定义值覆盖预设的对应字段（其余沿用预设），并钳到 0~1。
  assert.deepEqual(guideRect(portrait, "custom", { top: 0.2, bottom: 1.5, left: -1, right: 0.05 }), {
    top: 0.2,
    bottom: 1,
    left: 0,
    right: 0.05,
  });
});

test("normalizeRatios 保证 top < bottom（间距过小时围绕中线展开）", () => {
  assert.deepEqual(normalizeRatios({ top: 0.3, bottom: 0.5, left: 0, right: 0 }), {
    top: 0.3,
    bottom: 0.5,
    left: 0,
    right: 0,
  });
  const squeezed = normalizeRatios({ top: 0.48, bottom: 0.49, left: 0, right: 0 });
  assert.equal(squeezed.bottom - squeezed.top > 0.19, true); // 浮点下 0.2 会差 1e-16
});
