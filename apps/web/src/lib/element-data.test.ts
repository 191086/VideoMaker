import assert from "node:assert/strict";
import { test } from "node:test";
import { formatLabels, formatSeries, formatShape, fromPercent, parseLabels, parseSeries, parseShape, toPercent } from "./element-data.ts";

test("折线图数据一行一条 series，名称可省略，数值用逗号或空白分隔", () => {
  assert.deepEqual(parseSeries("训练集: 0.9, 0.6, 0.4\n验证集：1.0 0.7 0.5\n0.5, 0.4，0.3"), {
    value: [
      { name: "训练集", values: [0.9, 0.6, 0.4] },
      { name: "验证集", values: [1, 0.7, 0.5] },
      { values: [0.5, 0.4, 0.3] },
    ],
    error: null,
  });
  // 负数与小数都认；空行忽略。
  assert.deepEqual(parseSeries("\n-1 2\n\n3e-1, 4\n"), {
    value: [
      { values: [-1, 2] },
      { values: [0.3, 4] },
    ],
    error: null,
  });
  // 写回去的文本再解析一次得到同样的数据。
  const parsed = parseSeries("a: 1, 2\nb: 3, 4").value;
  assert.equal(formatSeries(parsed), "a: 1, 2\nb: 3, 4");
  assert.deepEqual(parseSeries(formatSeries(parsed)).value, parsed);
  assert.equal(formatSeries(undefined), "");
});

test("折线图数据的错误带行号，整段不提交", () => {
  assert.equal(parseSeries("").error, "至少要有一条 series");
  assert.equal(parseSeries("a: 1").error, "第 1 行至少要有 2 个数值");
  assert.equal(parseSeries("a: 1, 2\nb: 1, x").error, "第 2 行的「x」不是数字");
  assert.equal(parseSeries("a: 1, 2\nb: 1, 2, 3").error, "各条 series 的数值个数要一致（每行的数字一样多）");
  assert.equal(parseSeries("1, 2\n2, 3\n3, 4\n4, 5\n5, 6\n6, 7\n7, 8").error, "最多 6 条 series");
});

test("类目标签按逗号或分号切分并去掉空白，标签里的空格保留", () => {
  assert.deepEqual(parseLabels(" 第 1 轮, epoch 2；第三轮,,"), ["第 1 轮", "epoch 2", "第三轮"]);
  assert.deepEqual(parseLabels(""), []);
  assert.equal(formatLabels(["a", "epoch 2"]), "a, epoch 2");
  assert.equal(formatLabels(undefined), "");
});

test("形状标注接受逗号、乘号或空格分隔的正整数", () => {
  assert.deepEqual(parseShape("2, 3, 4"), { value: [2, 3, 4], error: null });
  assert.deepEqual(parseShape("2×3×4"), { value: [2, 3, 4], error: null });
  assert.deepEqual(parseShape("2 X 3"), { value: [2, 3], error: null });
  assert.deepEqual(parseShape("  "), { value: [], error: null });
  assert.equal(parseShape("2, 0").error, "「0」不是正整数");
  assert.equal(parseShape("2, 2.5").error, "「2.5」不是正整数");
  assert.equal(parseShape("1 2 3 4 5").error, "最多标注 4 维");
  assert.equal(formatShape([2, 3, 4]), "2 × 3 × 4");
  assert.equal(formatShape(undefined), "");
});

test("图上标注的比例与百分比互转，并夹在 0~100% 之间", () => {
  assert.equal(toPercent(0.335), 33.5);
  assert.equal(toPercent(undefined), 0);
  assert.equal(fromPercent(33.5), 0.335);
  assert.equal(fromPercent(120), 1);
  assert.equal(fromPercent(-5), 0);
  assert.equal(toPercent(fromPercent(12.3)), 12.3);
});
