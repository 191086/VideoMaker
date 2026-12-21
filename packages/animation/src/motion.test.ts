import test from "node:test";
import assert from "node:assert/strict";
import type { SceneAnimation, SceneElement } from "@videomaker/scene-dsl";
import {
  applyMotionOverrides,
  cameraSubtitleTransform,
  resolveCameraView,
  viewBoxOf,
} from "./motion.ts";

const canvas = { width: 1080, height: 1920 };
const fullView = { x: 0, y: 0, width: canvas.width, height: canvas.height };

function shape(id: string, x: number, text = "t = 0"): SceneElement {
  return {
    id,
    type: "shape",
    props: { x, y: 300, width: 200, height: 200, shape: "circle", fill: "accent" },
  } as SceneElement;
}

function textEl(id: string, text: string): SceneElement {
  return {
    id,
    type: "text",
    props: { x: 100, y: 900, width: 400, height: 60, text },
  } as SceneElement;
}

test("resolveCameraView：没有 camera 动画时是全景", () => {
  const animations: SceneAnimation[] = [
    { type: "fade_in", target: "a", start: 0, end: 1, easing: "linear" },
  ];
  assert.deepEqual(resolveCameraView(animations, canvas, 5), fullView);
  assert.equal(viewBoxOf(resolveCameraView(animations, canvas, 5), canvas), undefined);
});

test("resolveCameraView：进行中的 camera 在全景与目标之间插值", () => {
  const view = { x: 100, y: 200, width: 540, height: 960 };
  const animations: SceneAnimation[] = [
    { type: "camera", target: "camera", start: 0, end: 4, view, easing: "linear" },
  ];
  // t=2 是线性中点。
  assert.deepEqual(resolveCameraView(animations, canvas, 2), {
    x: 50,
    y: 100,
    width: (canvas.width + view.width) / 2,
    height: (canvas.height + view.height) / 2,
  });
  // 结束后停在目标视窗。
  assert.deepEqual(resolveCameraView(animations, canvas, 9), view);
  // 未开始时保持全景（后续的 camera 不影响当前视窗）。
  assert.deepEqual(resolveCameraView(animations, canvas, -0.5), fullView);
});

test("resolveCameraView：多段 camera 链式衔接，每段从上一段终点出发", () => {
  const first = { x: 100, y: 100, width: 540, height: 960 };
  const second = { x: 300, y: 400, width: 270, height: 480 };
  const animations: SceneAnimation[] = [
    { type: "camera", target: "camera", start: 0, end: 2, view: first, easing: "linear" },
    { type: "camera", target: "camera", start: 2, end: 4, view: second, easing: "linear" },
  ];
  // t=3：第二段进行到一半，从 first 向 second 走一半。
  assert.deepEqual(resolveCameraView(animations, canvas, 3), {
    x: (first.x + second.x) / 2,
    y: (first.y + second.y) / 2,
    width: (first.width + second.width) / 2,
    height: (first.height + second.height) / 2,
  });
});

test("viewBoxOf 与 cameraSubtitleTransform：全景恒等、局部映射", () => {
  const view = { x: 108, y: 192, width: 540, height: 960 };
  assert.equal(viewBoxOf(view, canvas), "108 192 540 960");
  assert.equal(cameraSubtitleTransform(view, canvas), "translate(108 192) scale(0.5 0.5)");
  assert.equal(cameraSubtitleTransform(fullView, canvas), undefined);
});

test("applyMotionOverrides：track 同帧驱动数值属性与文本模板", () => {
  const elements = [textEl("label", "t = 0"), shape("dot", 100)];
  const animations: SceneAnimation[] = [
    {
      type: "track",
      target: "label",
      start: 0,
      end: 10,
      from: 0,
      to: 10,
      easing: "linear",
      driven: [
        { element: "label", prop: "text", format: "第 {t} 步", decimals: 0 },
        { element: "dot", prop: "x", from: 100, to: 600 },
      ],
    },
  ];
  // 中点：t=5、dot.x=350；未触碰的 y/width 保持原值。
  const mid = applyMotionOverrides(elements, animations, 5);
  const label = mid.find((el) => el.id === "label");
  const dot = mid.find((el) => el.id === "dot");
  assert.equal(label?.props.text, "第 5 步");
  assert.equal(dot?.props.x, 350);
  assert.equal(dot?.props.width, 200);
  // 结束后停在终态。
  const end = applyMotionOverrides(elements, animations, 12);
  assert.equal(end.find((el) => el.id === "dot")?.props.x, 600);
  assert.equal(end.find((el) => el.id === "label")?.props.text, "第 10 步");
  // 未开始时元素原样（保持引用）。
  assert.equal(applyMotionOverrides(elements, animations, -1), elements);
});

test("applyMotionOverrides：morph 几何插值、文本中点切换、toElement 被替代", () => {
  const from = textEl("a", "旧的结论");
  const to = textEl("b", "新的结论");
  (to.props as { x: number }).x = 500;
  (to.props as { width: number }).width = 800;
  const elements = [from, to];
  const animations: SceneAnimation[] = [
    { type: "morph", target: "a", start: 0, end: 2, toElement: "b", easing: "linear" },
  ];
  // 未开始：两个元素都在。
  assert.equal(applyMotionOverrides(elements, animations, -0.5).length, 2);
  // 中点（p=0.5）：几何走到一半，文本已切到目标（切换点是 >= 0.5）。
  const mid = applyMotionOverrides(elements, animations, 1);
  assert.equal(mid.length, 1, "morph 开始后 toElement 被替代");
  const a = mid[0];
  assert.equal(a.id, "a");
  assert.equal(a.props.text, "新的结论");
  assert.equal(a.props.x, (100 + 500) / 2);
  assert.equal(a.props.width, (400 + 800) / 2);
  // 中点之前：几何在插值，文本还是旧的。
  const early = applyMotionOverrides(elements, animations, 0.8);
  assert.equal(early[0].props.text, "旧的结论");
  assert.equal(early[0].props.x, 100 + 0.4 * (500 - 100));
  // 结束：保持 toElement 的几何与文本。
  const done = applyMotionOverrides(elements, animations, 3);
  assert.deepEqual(
    { ...done[0].props },
    { ...to.props },
    "morph 结束后 target 拥有 toElement 的 props",
  );
});

test("applyMotionOverrides：同一元素同一属性按 start 顺序后者覆盖", () => {
  const elements = [shape("dot", 0)];
  const animations: SceneAnimation[] = [
    { type: "track", target: "dot", start: 0, end: 2, from: 0, to: 100, easing: "linear",
      driven: [{ element: "dot", prop: "x", from: 0, to: 100 }] },
    { type: "track", target: "dot", start: 2, end: 4, from: 0, to: 1, easing: "linear",
      driven: [{ element: "dot", prop: "x", from: 100, to: 300 }] },
  ];
  assert.equal(applyMotionOverrides(elements, animations, 1)[0].props.x, 50);
  assert.equal(applyMotionOverrides(elements, animations, 3)[0].props.x, 200);
  assert.equal(applyMotionOverrides(elements, animations, 5)[0].props.x, 300);
});

test("applyMotionOverrides：track 的点路径驱动嵌套属性（卷积核窗口滑动）", () => {
  const element = {
    id: "fm",
    type: "feature_map",
    props: {
      x: 100,
      y: 300,
      width: 400,
      height: 400,
      values: [
        [0.1, 0.2, 0.3],
        [0.4, 0.5, 0.6],
        [0.7, 0.8, 0.9],
      ],
      focus: { row: 0, col: 0, rows: 2, cols: 2 },
    },
  } as unknown as SceneElement;
  const animations: SceneAnimation[] = [
    {
      type: "track",
      target: "fm",
      start: 0,
      end: 2,
      from: 0,
      to: 1,
      easing: "linear",
      driven: [
        { element: "fm", prop: "focus.row", from: 0, to: 1 },
        { element: "fm", prop: "focus.col", from: 0, to: 1 },
      ],
    },
  ];
  const mid = applyMotionOverrides([element], animations, 1)[0];
  // 嵌套对象被替换成新对象，其它字段保持。
  assert.deepEqual(mid.props.focus, { row: 0.5, col: 0.5, rows: 2, cols: 2 });
  assert.equal(mid.props.values, element.props.values, "未被触碰的属性保持引用");
  // 全景结束：窗口停在 (1,1)。
  const end = applyMotionOverrides([element], animations, 5)[0];
  assert.deepEqual(end.props.focus, { row: 1, col: 1, rows: 2, cols: 2 });
});
