import test from "node:test";
import assert from "node:assert/strict";
import type { SceneAnimation } from "@videomaker/scene-dsl";
import { parseWordAnchor, resolveAnimationAnchors } from "./anchors.ts";

test("parseWordAnchor 解析词文本与偏移", () => {
  assert.deepEqual(parseWordAnchor("word:梯度"), { text: "梯度", offset: 0 });
  assert.deepEqual(parseWordAnchor("word:梯度+0.3"), { text: "梯度", offset: 0.3 });
  assert.deepEqual(parseWordAnchor("word:梯度-0.2"), { text: "梯度", offset: -0.2 });
  assert.equal(parseWordAnchor("word:"), null);
  assert.equal(parseWordAnchor("gradient"), null);
});

test("resolveAnimationAnchors 把窗口平移到真实语音时间", () => {
  const animations: SceneAnimation[] = [
    { type: "fade_in", target: "a", start: 0, end: 1, at: "word:梯度", easing: "ease_out" },
  ];
  const resolved = resolveAnimationAnchors(animations, [{ start: 1.2, end: 1.8, text: "梯度下降" }], 10);
  assert.equal(resolved[0].start, 1.2);
  assert.equal(resolved[0].end, 2.2);
  assert.equal(resolved[0].at, undefined);
});

test("找不到锚点时保留原始窗口", () => {
  const animations: SceneAnimation[] = [
    { type: "fade_in", target: "a", start: 0.5, end: 1.5, at: "word:不存在", easing: "ease_out" },
  ];
  const resolved = resolveAnimationAnchors(animations, [{ start: 1.2, end: 1.8, text: "梯度" }], 10);
  assert.deepEqual(resolved, animations);
});
