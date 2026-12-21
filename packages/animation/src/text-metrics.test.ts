import assert from "node:assert/strict";
import { test } from "node:test";
import raw from "../../scene-dsl/tokens/design-tokens.json" with { type: "json" };
import { canvasFontSpec, fitTitle, flowFontSize, measureEm } from "./text-metrics.ts";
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

test("canvas 度量用的 font 简写把字重写成数字：medium 关键字会被 canvas 拒绝，沿用上一次的字体", () => {
  assert.equal(canvasFontSpec("normal", 40, tokens.font.sans), `400 40px ${tokens.font.sans}`);
  assert.equal(canvasFontSpec("medium", 40, tokens.font.sans), `500 40px ${tokens.font.sans}`);
  assert.equal(canvasFontSpec("bold", 88, tokens.font.sans), `700 88px ${tokens.font.sans}`);
  // 三个字重得到的声明互不相同（否则度量缓存会串）。
  assert.equal(new Set(["normal", "medium", "bold"].map((w) => canvasFontSpec(w as "normal", 40, "serif"))).size, 3);
});

test("流程图节点的字号整张图统一，按最长的一行算；竖屏的取值与改造前一致", () => {
  const sizes = { nodeMin: tokens.type.nodeMin, callout: tokens.type.callout };
  // 竖屏 pipeline（节点 680 宽）：带公式说明的节点不会比别的节点小一号，整张图都是 callout (34)。
  const portrait = [
    { width: 680, height: 120, label: "计算梯度\n∇J(θ)" },
    { width: 680, height: 120, label: "更新参数\nθ ← θ − η∇J(θ)" },
    { width: 680, height: 120, label: "判断收敛\n否则继续迭代" },
  ];
  assert.equal(flowFontSize(portrait, sizes), 34);
  // 横屏 pipeline（节点 420 宽）：按总字数算，中间的节点只有 21px；按最长的一行算，三个节点同为 28.57px。
  assert.equal(flowFontSize(portrait.map((node) => ({ ...node, width: 420 })), sizes), 420 / (14 * 1.05));
  // 一行都放不进高度时（很矮的节点）按高度限制；再挤也不低于 nodeMin。
  assert.equal(flowFontSize([{ width: 680, height: 60, label: "很短" }], sizes), 27);
  assert.equal(flowFontSize([{ width: 40, height: 20, label: "特别长的一段文字" }], sizes), sizes.nodeMin);
});
