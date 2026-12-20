import assert from "node:assert/strict";
import { test } from "node:test";
import { formatTick, groupCues, packRows, positionToTime, tickStep, tickTimes, timeToPercent } from "./timeline.ts";

test("刻度间隔取整数档，相邻刻度至少隔 72 像素", () => {
  // 4.5 秒铺在 600 像素上：每格至少 0.54 秒 → 取 1 秒。
  assert.equal(tickStep(4.5, 600), 1);
  // 60 秒铺在 600 像素上：每格至少 7.2 秒 → 取 10 秒。
  assert.equal(tickStep(60, 600), 10);
  // 0.8 秒铺在 600 像素上：每格至少 0.096 秒 → 取 0.1 秒。
  assert.equal(tickStep(0.8, 600), 0.1);
  assert.equal(tickStep(0, 600), 1);
  assert.equal(tickStep(5, 0), 1);
  assert.deepEqual(tickTimes(4.5, 1), [0, 1, 2, 3, 4]);
  assert.deepEqual(tickTimes(4, 1), [0, 1, 2, 3, 4]);
  assert.deepEqual(tickTimes(0.8, 0.1), [0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8]);
  assert.deepEqual(tickTimes(5, 0), []);
});

test("刻度标签：秒不带多余小数，满一分钟用 m:ss", () => {
  assert.equal(formatTick(3), "3");
  assert.equal(formatTick(2.5), "2.5");
  assert.equal(formatTick(0.30000000000000004), "0.3");
  assert.equal(formatTick(60), "1:00");
  assert.equal(formatTick(75.5), "1:15.5");
  assert.equal(formatTick(125), "2:05");
});

test("时间与轨道位置互换，位置换算出的时间夹在时长以内", () => {
  assert.equal(timeToPercent(1.5, 6), 25);
  assert.equal(timeToPercent(3, 0), 0);
  assert.equal(positionToTime(0.25, 6), 1.5);
  assert.equal(positionToTime(1.4, 6), 6);
  assert.equal(positionToTime(-0.2, 6), 0);
});

test("动画条按开始时间排进第一条空着的行，首尾相接不算重叠", () => {
  const items = [
    { id: "c", start: 2, end: 4 },
    { id: "a", start: 0, end: 2 },
    { id: "b", start: 1, end: 3 },
    { id: "d", start: 4, end: 5 },
  ];
  assert.deepEqual(
    packRows(items).map((row) => row.map((item) => item.id)),
    [
      ["a", "c", "d"],
      ["b"],
    ],
  );
  // 输入顺序不被修改。
  assert.deepEqual(
    items.map((item) => item.id),
    ["c", "a", "b", "d"],
  );
  assert.deepEqual(packRows([]), []);
});

test("旁白的词级时间戳按间隙合并成段，中英文之间按需补空格", () => {
  const cues = [
    { start: 0, end: 0.3, text: "想象" },
    { start: 0.32, end: 0.6, text: "你站在" },
    { start: 1.2, end: 1.5, text: "山坡上" },
    { start: 1.7, end: 2.1, text: "loss" },
    { start: 2.2, end: 2.4, text: "下降" },
    { start: 2.9, end: 3.4, text: "SGD" },
    { start: 3.5, end: 3.9, text: "update" },
  ];
  assert.deepEqual(groupCues(cues), [
    { start: 0, end: 0.6, text: "想象你站在" },
    { start: 1.2, end: 2.4, text: "山坡上loss下降" },
    { start: 2.9, end: 3.9, text: "SGD update" },
  ]);
  // 后一个词先结束（时间戳略有重叠）时取较晚的结束时间；输入不被修改。
  const overlapping = [
    { start: 0, end: 0.5, text: "a" },
    { start: 0.2, end: 0.4, text: "b" },
  ];
  assert.deepEqual(groupCues(overlapping), [{ start: 0, end: 0.5, text: "a b" }]);
  assert.deepEqual(overlapping[0], { start: 0, end: 0.5, text: "a" });
});
