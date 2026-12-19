import assert from "node:assert/strict";
import { test } from "node:test";
import { TRANSITION_DEFAULT_SECONDS, entranceProgress, entranceStyle, transitionSeconds } from "./transitions.ts";

test("转场时长：场景给了就用场景的，没给取默认值，没有转场为 0", () => {
  assert.equal(transitionSeconds({ type: "fade", duration: 0.8 }), 0.8);
  assert.equal(transitionSeconds({ type: "slide", duration: 0 }), TRANSITION_DEFAULT_SECONDS.slide);
  assert.equal(transitionSeconds({ type: "none", duration: 0.4 }), 0);
  assert.equal(transitionSeconds(null), 0);
  assert.equal(transitionSeconds(undefined), 0);
});

test("入场进度只在叠化时间内有值", () => {
  const fade = { type: "fade", duration: 0.4 } as const;
  assert.equal(entranceProgress(fade, 0), 0);
  assert.ok(Math.abs(entranceProgress(fade, 0.2)! - 0.5) < 1e-9);
  assert.equal(entranceProgress(fade, 0.39)!.valueOf() > 0.97, true);
  assert.equal(entranceProgress(fade, 0.4), null);
  assert.equal(entranceProgress(fade, 5), null);
  // 负时间钳到 0；没有转场始终为 null。
  assert.equal(entranceProgress(fade, -1), 0);
  assert.equal(entranceProgress({ type: "none", duration: 0.4 }, 0), null);
  assert.equal(entranceProgress(null, 0), null);
});

test("入场动效的方向与成片里的 xfade 一致", () => {
  const half = (type: "fade" | "slide" | "wipe") => entranceStyle({ type, duration: 1 }, 0.5);
  // fade：xfade=fade，新画面的不透明度随进度变化。
  assert.deepEqual(half("fade"), { opacity: 0.5 });
  // slide：xfade=slideleft，新画面从右侧滑入（开始时整体在画面右边之外）。
  assert.deepEqual(half("slide"), { transform: "translateX(50.000%)" });
  assert.deepEqual(entranceStyle({ type: "slide", duration: 1 }, 0), { transform: "translateX(100.000%)" });
  assert.deepEqual(entranceStyle({ type: "slide", duration: 1 }, 0.999), { transform: "translateX(0.100%)" });
  // wipe：xfade=wipeleft，新画面从右侧揭开、揭开线向左移动——可见区域是画面右边逐渐变大的那一段。
  assert.deepEqual(half("wipe"), { clipPath: "inset(0 0 0 50.000%)" });
  assert.deepEqual(entranceStyle({ type: "wipe", duration: 1 }, 0.25), { clipPath: "inset(0 0 0 75.000%)" });
  // 演完或没有转场：不加任何样式。
  assert.equal(entranceStyle({ type: "fade", duration: 0.4 }, 0.4), null);
  assert.equal(entranceStyle({ type: "none", duration: 0.4 }, 0), null);
  assert.equal(entranceStyle(null, 0), null);
  assert.equal(entranceStyle(undefined, 0), null);
});
