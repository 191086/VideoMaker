import assert from "node:assert/strict";
import { test } from "node:test";
import { categoryXs, formatNumber, layoutLegend, lineChartRange, niceStep, tickValues } from "./scale.ts";
import { annotationBox, imageContentBox, labelPosition } from "./image-fit.ts";

test("刻度步长取 1 / 2 / 2.5 / 5 × 10ⁿ，刻度值按步长自己的精度取整", () => {
  assert.equal(niceStep(10, 4), 2.5);
  assert.equal(niceStep(16, 4), 5);
  assert.equal(niceStep(0.9, 4), 0.25);
  assert.equal(niceStep(0, 4), 1);
  // 2.5 与 0.25 这类步长曾被按 0 / 1 位小数取整，标签成了 3 / 0.3，与刻度位置对不上。
  assert.deepEqual(tickValues(0, 10, 2.5), [0, 2.5, 5, 7.5, 10]);
  assert.deepEqual(tickValues(0, 1, 0.25), [0, 0.25, 0.5, 0.75, 1]);
  assert.deepEqual(tickValues(-5, 10, 2.5), [-5, -2.5, 0, 2.5, 5, 7.5, 10]);
  assert.deepEqual(tickValues(0, 16, 5), [0, 5, 10, 15]);
  assert.deepEqual(tickValues(0.1, 0.9, 0.2), [0.2, 0.4, 0.6, 0.8]);
  // 范围退化时至少给出两端。
  assert.deepEqual(tickValues(3, 3, 1), [3, 3]);
  assert.deepEqual(tickValues(0, 5, 0), [0, 5]);
  assert.equal(formatNumber(2.5), "2.5");
  assert.equal(formatNumber(0.30000000000000004), "0.3");
  assert.equal(formatNumber(Number.NaN), "—");
});

test("折线图没给的范围按数据取整刻度并包含 0，给了的那一端原样使用", () => {
  // 损失从 3.2 降到 0.4：0 ~ 4，每格 1。
  assert.deepEqual(lineChartRange([3.2, 1.7, 0.4]), { min: 0, max: 4, ticks: [0, 1, 2, 3, 4] });
  // 准确率 0.62 ~ 0.91：向上取到 1，每格 0.25。
  assert.deepEqual(lineChartRange([0.62, 0.91]), { min: 0, max: 1, ticks: [0, 0.25, 0.5, 0.75, 1] });
  // 有负值时下限也取整。
  assert.deepEqual(lineChartRange([-3, 1, 4]), { min: -4, max: 4, ticks: [-4, -2, 0, 2, 4] });
  // 只有 yMax：下限仍取到 0 或数据最小值。
  assert.deepEqual(lineChartRange([0.3, 0.9], undefined, 2), { min: 0, max: 2, ticks: [0, 0.5, 1, 1.5, 2] });
  assert.deepEqual(lineChartRange([-5, -1], undefined, 10), { min: -5, max: 10, ticks: [-5, 0, 5, 10] });
  // 只有 yMin：上限按数据取整。
  assert.deepEqual(lineChartRange([2, 6], 0), { min: 0, max: 6, ticks: [0, 2, 4, 6] });
  // 两端都给：按给定范围，数据点超出也不改。
  assert.deepEqual(lineChartRange([1, 9], 2, 4), { min: 2, max: 4, ticks: [2, 2.5, 3, 3.5, 4] });
  // 全是同一个值也不会除零。
  assert.deepEqual(lineChartRange([0, 0]), { min: 0, max: 1, ticks: [0, 0.25, 0.5, 0.75, 1] });
});

test("类目 x 轴等距排开、首尾贴边，图例放不下就换行", () => {
  assert.deepEqual(categoryXs(100, 300, 4), [100, 200, 300, 400]);
  assert.deepEqual(categoryXs(100, 300, 1), [250]);
  assert.deepEqual(categoryXs(100, 300, 0), []);

  // 三条各 100 宽、间隔 10：一行放得下两条（210 + 10 + 100 > 310），第三条换行；正好放下（320）就不换。
  assert.deepEqual(layoutLegend([100, 100, 100], 10, 320), [
    { x: 0, row: 0 },
    { x: 110, row: 0 },
    { x: 220, row: 0 },
  ]);
  assert.deepEqual(layoutLegend([100, 100, 100], 10, 310), [
    { x: 0, row: 0 },
    { x: 110, row: 0 },
    { x: 0, row: 1 },
  ]);
  // 第一条比整行还宽时也照样放在第一行。
  assert.deepEqual(layoutLegend([500, 40], 10, 300), [
    { x: 0, row: 0 },
    { x: 0, row: 1 },
  ]);
});

test("图片画面按 fit 与宽高比在元素盒内居中，标注框按画面换算", () => {
  // 16:9 的图放进 800×600（4:3）的框：contain 上下留白（800×450），cover 盖满高度、左右溢出（1066.67×600）。
  assert.deepEqual(imageContentBox(800, 600, "contain", 16 / 9), { x: 0, y: 75, width: 800, height: 450 });
  const cover = imageContentBox(800, 600, "cover", 16 / 9);
  assert.deepEqual([cover.y, cover.height, Math.round(cover.width), Math.round(cover.x)], [0, 600, 1067, -133]);
  // 竖图放进横框。
  assert.deepEqual(imageContentBox(800, 600, "contain", 0.5), { x: 250, y: 0, width: 300, height: 600 });
  // 没给宽高比：当作铺满元素盒，与不裁剪的旧渲染一致。
  assert.deepEqual(imageContentBox(800, 600, "contain"), { x: 0, y: 0, width: 800, height: 600 });
  assert.deepEqual(imageContentBox(800, 600, "cover"), { x: 0, y: 0, width: 800, height: 600 });
  assert.deepEqual(imageContentBox(800, 600, "cover", 0), { x: 0, y: 0, width: 800, height: 600 });

  // 画面 (0, 75, 800, 450)：相对 (0.25, 0.2, 0.5, 0.4) 的标注框换算成像素。
  const content = imageContentBox(800, 600, "contain", 16 / 9);
  assert.deepEqual(annotationBox({ x: 0.25, y: 0.2, width: 0.5, height: 0.4 }, content, 24), {
    x: 200,
    y: 165,
    width: 400,
    height: 180,
    point: false,
  });
  // 只给一边按正方形补全；都不给是以该点为中心的标记。
  assert.deepEqual(annotationBox({ x: 0.5, y: 0.5, width: 0.1 }, content, 24), { x: 400, y: 300, width: 80, height: 80, point: false });
  assert.deepEqual(annotationBox({ x: 0.5, y: 0.5 }, content, 24), { x: 388, y: 288, width: 24, height: 24, point: true });
});

test("标注文字默认贴在框的上方，顶上放不下就挪到下方，左右不出元素盒", () => {
  // 居中后左边越界 → 贴左；右边同理。
  assert.deepEqual(labelPosition({ x: 20, y: 300, width: 100, height: 100 }, 160, 36, 10, 800), { x: 0, y: 254 });
  assert.deepEqual(labelPosition({ x: 720, y: 300, width: 60, height: 100 }, 160, 36, 10, 800), { x: 640, y: 254 });
  assert.deepEqual(labelPosition({ x: 300, y: 300, width: 200, height: 100 }, 160, 36, 10, 800), { x: 320, y: 254 });
  // 框顶在 20：上方放不下 36 + 10 → 放到框下方。
  assert.deepEqual(labelPosition({ x: 300, y: 20, width: 200, height: 100 }, 160, 36, 10, 800), { x: 320, y: 130 });
});
