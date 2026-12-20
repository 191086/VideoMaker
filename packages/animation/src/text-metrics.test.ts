import assert from "node:assert/strict";
import { test } from "node:test";
import raw from "../../scene-dsl/tokens/design-tokens.json" with { type: "json" };
import { fitTitle, measureEm } from "./text-metrics.ts";
import { createTokens } from "./tokens.ts";

const tokens = createTokens(raw);
const box = (text: string) => {
  const fit = fitTitle(text, tokens);
  // 盒子在标题区（y=200、高 130）内垂直居中。
  return [fit.fontSize, fit.height, Math.round((tokens.zones.title.y + (tokens.zones.title.height - fit.height) / 2) * 100) / 100, fit.text];
};

test("标题在标题区放不下时退到小一档的字阶，盒子随行数长高；与 Python 侧 fit_title 取值一致", () => {
  // 短标题：几何与之前完全一样（title / 高 90 / y 220）。
  assert.deepEqual(box("梯度下降").slice(0, 3), ["title", 90, 220]);

  // 18 个字在 title 字号下折成两行放不下：退到 subtitle，一行放得下，几何不变。
  assert.deepEqual(box("想象你站在山坡上，蒙着眼（改过标题）").slice(0, 3), ["subtitle", 90, 220]);

  // 22 个字在 subtitle 下折成两行：盒子长到 112，在标题区内居中（y 209），不压到从 360 开始的内容区。
  assert.deepEqual(box("从零开始讲解广义优势估计的数学推导与计算过程").slice(0, 3), ["subtitle", 112, 209]);
  assert.ok(209 + 112 <= 330);

  // subtitle 两行放得下（约 43 个字以内）就一直用它；再长退到 callout。
  assert.equal(fitTitle("很长的标题".repeat(8), tokens).fontSize, "subtitle");
  assert.equal(fitTitle("很长的标题".repeat(9), tokens).fontSize, "callout");

  // 极长的标题退到最小一档后按容量截断，加省略号。
  const huge = fitTitle("很长的标题".repeat(30), tokens);
  assert.equal(huge.fontSize, "body");
  assert.ok(huge.text.endsWith("…"));
  assert.ok(huge.text.length < "很长的标题".repeat(30).length);
});

test("字号缩放后仍按缩放后的字号判断放不放得下", () => {
  const scaled = createTokens(raw, { palette: "emerald", fontScale: 1.3, motion: "normal" });
  // 12 个字：默认字号下一行放得下；放大 1.3 倍后折行放不下，退到 subtitle。
  assert.equal(fitTitle("从零开始讲解广义优势估计", tokens).fontSize, "title");
  assert.equal(fitTitle("从零开始讲解广义优势估计", scaled).fontSize, "subtitle");
});

test("字符宽度估算与服务端 measure_em 一致：全角 1em、数学符号 0.8em、其余 0.55em、空格 0.3em", () => {
  assert.equal(measureEm("中"), 1);
  assert.equal(measureEm("，"), 1);
  assert.equal(measureEm("∇"), 0.8);
  assert.equal(measureEm("a"), 0.55);
  assert.equal(measureEm(" "), 0.3);
  assert.equal(measureEm(""), 0);
});
