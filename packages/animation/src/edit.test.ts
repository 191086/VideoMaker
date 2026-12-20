import assert from "node:assert/strict";
import { test } from "node:test";
import type { Scene } from "@videomaker/scene-dsl";
import { resizeElement, resizeFromCorner, translateElement } from "./edit.ts";

const BOX = { x: 100, y: 200, width: 400, height: 200 };

test("拖右下角：对面的左上角不动，尺寸跟着指针变", () => {
  assert.deepEqual(resizeFromCorner(BOX, "se", { x: 50, y: -40 }, false), { x: 100, y: 200, width: 450, height: 160 });
  // 向内拖到比最小尺寸还小：宽高至少 1。
  assert.deepEqual(resizeFromCorner(BOX, "se", { x: -500, y: -500 }, false), { x: 100, y: 200, width: 1, height: 1 });
});

test("拖其余三个角时各自的对面角不动", () => {
  // 左上角向左上拉 20, 10：左上角变成 (80, 190)，右下角 (500, 400) 不变。
  assert.deepEqual(resizeFromCorner(BOX, "nw", { x: -20, y: -10 }, false), { x: 80, y: 190, width: 420, height: 210 });
  // 右上角向右拉 40、向下拉 20：底边 y = 400 不变，左边 x = 100 不变。
  assert.deepEqual(resizeFromCorner(BOX, "ne", { x: 40, y: 20 }, false), { x: 100, y: 220, width: 440, height: 180 });
  // 左下角向左拉 60：顶边与右边不动。
  assert.deepEqual(resizeFromCorner(BOX, "sw", { x: -60, y: 25 }, false), { x: 40, y: 200, width: 460, height: 225 });
});

test("锁定宽高比时等比缩放，取变化幅度更大的方向", () => {
  // 宽 400 高 200（2:1）：纵向拉大 60（30%）的幅度大于横向拉大 100（25%），以纵向为准：高 260、宽 520。
  assert.deepEqual(resizeFromCorner(BOX, "se", { x: 100, y: 60 }, true), { x: 100, y: 200, width: 520, height: 260 });
  // 只有横向变化：500 × 250。
  assert.deepEqual(resizeFromCorner(BOX, "se", { x: 100, y: 0 }, true), { x: 100, y: 200, width: 500, height: 250 });
  // 向内拖不会把任何一个方向拖到 0 以下：最小缩到让较小的一边等于 1。
  assert.deepEqual(resizeFromCorner(BOX, "se", { x: -500, y: -500 }, true), { x: 100, y: 200, width: 2, height: 1 });
  // 从左上角等比放大：右下角 (500, 400) 不动。
  assert.deepEqual(resizeFromCorner(BOX, "nw", { x: -200, y: 0 }, true), { x: -100, y: 100, width: 600, height: 300 });
});

test("缩放结果写回场景：只改这一个元素的盒子，箭头不受影响", () => {
  const scene = {
    scene_id: "s",
    title: "t",
    duration: 5,
    canvas: { width: 1080, height: 1920, background: "background" },
    elements: [
      { id: "a", type: "text", props: { ...BOX, text: "你好" } },
      { id: "b", type: "arrow", props: { x: 0, y: 0, x1: 0, y1: 0, x2: 10, y2: 10 } },
    ],
    animations: [],
    transition: { type: "none", duration: 0 },
  } as unknown as Scene;
  const resized = resizeElement(scene, "a", { x: 80, y: 180, width: 460, height: 240 });
  assert.deepEqual(resized.elements[0]?.props, { x: 80, y: 180, width: 460, height: 240, text: "你好" });
  // 输入场景不被修改；箭头没有尺寸，原样返回。
  assert.deepEqual(scene.elements[0]?.props, { ...BOX, text: "你好" });
  assert.deepEqual(resizeElement(scene, "b", { x: 0, y: 0, width: 1, height: 1 }), scene);
  // 平移只动 x / y，不动尺寸（缩放与平移互不干扰）。
  assert.deepEqual(translateElement(scene, "a", { x: 10, y: -5 }).elements[0]?.props, { x: 110, y: 195, width: 400, height: 200, text: "你好" });
});
