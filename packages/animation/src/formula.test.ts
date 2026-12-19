import assert from "node:assert/strict";
import { test } from "node:test";
import type { Scene } from "@videomaker/scene-dsl";
import {
  detectFormulaFormat,
  latexError,
  latexPlainText,
  renderLatex,
  resolveFormulaFormat,
  sceneUsesLatex,
} from "./formula.ts";

test("公式格式按内容识别：含 LaTeX 命令才是 LaTeX，Unicode 数学文本保持纯文本", () => {
  assert.equal(detectFormulaFormat("\\theta \\leftarrow \\theta - \\eta \\nabla J(\\theta)"), "latex");
  assert.equal(detectFormulaFormat("\\frac{a}{b}"), "latex");
  assert.equal(detectFormulaFormat("x^{2} + y_{1}"), "latex");
  assert.equal(detectFormulaFormat("a & b"), "latex");
  assert.equal(detectFormulaFormat("θ ← θ − η · ∇J(θ)"), "unicode");
  assert.equal(detectFormulaFormat("IoU = 交集面积 / 并集面积"), "unicode");
  assert.equal(detectFormulaFormat(""), "unicode");
});

test("显式 format 覆盖自动识别", () => {
  assert.equal(resolveFormulaFormat({ text: "θ ← θ", format: "unicode" }), "unicode");
  assert.equal(resolveFormulaFormat({ text: "θ ← θ", format: "latex" }), "latex");
  assert.equal(resolveFormulaFormat({ text: "θ ← θ" }), "unicode");
  assert.equal(resolveFormulaFormat({ text: "\\alpha", format: undefined }), "latex");
});

test("KaTeX 渲染合法 LaTeX，并对写坏的公式返回错误而不是残缺输出", () => {
  const ok = renderLatex("\\theta_{t+1} = \\theta_t - \\eta\\,\\nabla_{\\theta} J(\\theta_t)");
  assert.equal(ok.error, null);
  assert.equal(ok.blocks.length, 1);
  assert.match(ok.blocks[0] ?? "", /class="katex"/);
  // 多行公式每行一个片段，空行保留占位。
  const multi = renderLatex("a^2\n\n+b^2");
  assert.equal(multi.blocks.length, 3);
  assert.equal(multi.blocks[1], "");

  const broken = renderLatex("\\frac{a");
  assert.notEqual(broken.error, null);
  assert.deepEqual(broken.blocks, []);
  assert.match(latexError("\\begin{aligned}a &= b\\end{bmatrix}") ?? "", /Mismatch/);
  assert.equal(latexError("\\left( a + b \\right)"), null);
});

test("LLM 习惯的 $…$ 定界符在渲染前被剥掉", () => {
  const wrapped = renderLatex("$E = mc^2$");
  assert.equal(wrapped.error, null);
  assert.equal(wrapped.blocks.length, 1);
  assert.equal(renderLatex("$$\\sum_{i=1}^{n} x_i$$").error, null);
  assert.equal(renderLatex("$a$ + $b$").error, null);
});

test("LaTeX 可见文本去掉排版记号，供布局 lint 估算宽度", () => {
  assert.equal(latexPlainText("\\frac{a}{b} + x^{2}"), "ab + x2");
  assert.equal(latexPlainText("\\theta\\,\\nabla_{\\theta} J"), "_ J");
  assert.equal(latexPlainText("\\begin{bmatrix} a & b \\\\ c & d \\end{bmatrix}"), " a  b \\c  d ");
  assert.equal(latexPlainText("\\sum_{i=1}^{N} \\left( x_i \\right)"), "_i=1N ( x_i )");
  assert.equal(latexPlainText("θ ← θ − η"), "θ ← θ − η");
});

test("场景含 LaTeX 公式时才需要加载 KaTeX 字体", () => {
  const scene = (texts: string[]): Pick<Scene, "elements"> => ({
    elements: texts.map((text, i) => ({ id: `f${i}`, type: "formula" as const, props: { x: 0, y: 0, width: 10, height: 10, text } })),
  });
  assert.equal(sceneUsesLatex(scene(["θ ← θ − η"])), false);
  assert.equal(sceneUsesLatex(scene([])), false);
  assert.equal(sceneUsesLatex(scene(["θ ← θ − η", "J(\\theta)"])), true);
});
