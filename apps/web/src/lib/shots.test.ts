import assert from "node:assert/strict";
import { test } from "node:test";
import { defaultStarts, partsAt, shareDuration, splitSentences } from "./shots.ts";

const NARRATION =
  "想象你站在山坡上，蒙着眼睛想走到最低点。\n你能感觉脚下的坡度，于是朝下坡方向迈一小步。每一步的方向由负梯度给出……";
const compact = (text: string) => text.replace(/\s/g, "");

test("旁白按标点切成一句一句，标点留在句尾，连续标点算同一处", () => {
  assert.deepEqual(
    splitSentences(NARRATION).map((sentence) => [sentence.text, sentence.major]),
    [
      ["想象你站在山坡上，", false],
      // 句号后面的换行属于同一处停顿；省略号（两个字符）也是一处。
      ["蒙着眼睛想走到最低点。\n", true],
      ["你能感觉脚下的坡度，", false],
      ["于是朝下坡方向迈一小步。", true],
      ["每一步的方向由负梯度给出……", true],
    ],
  );
  // 末尾没有标点的残句自己算一句；只剩空白就并回上一句。
  assert.deepEqual(splitSentences("先给问题。再给解释  "), [
    { text: "先给问题。", major: true },
    { text: "再给解释  ", major: true },
  ]);
  assert.deepEqual(splitSentences("没有标点的一句话"), [{ text: "没有标点的一句话", major: true }]);
  assert.deepEqual(splitSentences("   "), []);
});

test("默认在每个句末标点处拆开，按勾选的起点归段，各段拼起来还是原来的旁白", () => {
  const sentences = splitSentences(NARRATION);
  const parts = partsAt(sentences, defaultStarts(sentences));
  // 各段首尾的空白去掉（换行紧跟句号，被一并去掉）。
  assert.deepEqual(parts, [
    "想象你站在山坡上，蒙着眼睛想走到最低点。",
    "你能感觉脚下的坡度，于是朝下坡方向迈一小步。",
    "每一步的方向由负梯度给出……",
  ]);
  // 服务端按「忽略空白后拼接相等」校验。
  assert.equal(compact(parts.join("")), compact(NARRATION));

  // 只在后一个句号处拆：段内的换行与空格保留。
  assert.deepEqual(partsAt(sentences, [true, false, false, false, true]), [
    "想象你站在山坡上，蒙着眼睛想走到最低点。\n你能感觉脚下的坡度，于是朝下坡方向迈一小步。",
    "每一步的方向由负梯度给出……",
  ]);

  // 逗号处也可以拆；第 0 句一定是开头，勾不勾都一样。
  const every = [
    "想象你站在山坡上，",
    "蒙着眼睛想走到最低点。",
    "你能感觉脚下的坡度，",
    "于是朝下坡方向迈一小步。",
    "每一步的方向由负梯度给出……",
  ];
  assert.deepEqual(partsAt(sentences, [true, true, true, true, true]), every);
  assert.deepEqual(partsAt(sentences, [false, true, true, true, true]), every);
  assert.equal(compact(every.join("")), compact(NARRATION));
});

test("预览时长按字数占比分摊，每段至少 2 秒", () => {
  // 9 字 / 19 字（标点计入）→ 12 秒分成 3.86 / 8.14，与服务端一致。
  const total = "想象你站在山坡上。你要走到最低点。每一步都朝下坡方向迈。".length;
  assert.equal(shareDuration("想象你站在山坡上。", total, 12), 3.86);
  assert.equal(shareDuration("你要走到最低点。每一步都朝下坡方向迈。", total, 12), 8.14);
  assert.equal(shareDuration("短。", 100, 10), 2);
});
