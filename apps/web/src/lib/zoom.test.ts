import assert from "node:assert/strict";
import { test } from "node:test";
import { MAX_ZOOM, MIN_ZOOM, anchoredScroll, fitScale, roundZoom, stepZoom, wheelZoom } from "./zoom.ts";

test("按档位缩放：从两档之间出发取相邻的一档，到头就停", () => {
  assert.equal(stepZoom(1, 1), 1.25);
  assert.equal(stepZoom(1, -1), 0.75);
  assert.equal(stepZoom(1.1, 1), 1.25);
  assert.equal(stepZoom(1.1, -1), 1);
  assert.equal(stepZoom(MAX_ZOOM, 1), MAX_ZOOM);
  assert.equal(stepZoom(MIN_ZOOM, -1), MIN_ZOOM);
});

test("滚轮连续缩放，放大与缩小互为倒数，并夹在范围内", () => {
  const inOnce = wheelZoom(1, -100);
  const outOnce = wheelZoom(1, 100);
  assert.ok(inOnce > 1.1 && inOnce < 1.2);
  assert.equal(roundZoom(inOnce * outOnce), 1);
  assert.equal(wheelZoom(MAX_ZOOM, -500), MAX_ZOOM);
  assert.equal(wheelZoom(MIN_ZOOM, 500), MIN_ZOOM);
  assert.equal(roundZoom(0.67 * 1.25), 0.84);
});

test("适应窗口的缩放倍率取宽高里放得下的那一侧", () => {
  // 1080×1920 的竖屏画布放进 600×800 的预览区：受高度限制。
  assert.equal(fitScale({ width: 600, height: 800 }, { width: 1080, height: 1920 }), 800 / 1920);
  // 放进又窄又高的区域：受宽度限制。
  assert.equal(fitScale({ width: 270, height: 2000 }, { width: 1080, height: 1920 }), 0.25);
  assert.equal(fitScale({ width: 0, height: 800 }, { width: 1080, height: 1920 }), 0);
});

test("缩放后光标下的画布点留在原处", () => {
  // 光标在可视区域 (100, 50)、已滚动 (200, 300)：放大一倍后，那个画布点仍在光标下。
  // (200 + 100) × 2 − 100 = 500，(300 + 50) × 2 − 50 = 650。
  assert.deepEqual(anchoredScroll({ left: 200, top: 300 }, { x: 100, y: 50 }, 1, 2), { left: 500, top: 650 });
  // 倍率不变时滚动位置也不变。
  assert.deepEqual(anchoredScroll({ left: 120, top: 40 }, { x: 10, y: 10 }, 1.5, 1.5), { left: 120, top: 40 });
});
