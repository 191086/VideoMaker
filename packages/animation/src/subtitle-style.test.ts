import assert from "node:assert/strict";
import { test } from "node:test";
import { anyHit, highlightSegments } from "./subtitle-style.ts";

test("关键词高亮把一行切成染色片段：最早命中优先，更长的词更具体", () => {
  assert.deepEqual(highlightSegments("沿着负梯度方向更新参数", ["梯度"]), [
    { text: "沿着负", hit: false },
    { text: "梯度", hit: true },
    { text: "方向更新参数", hit: false },
  ]);
  // 同一位置命中的两个词，更长的赢（损失函数 比 损失 更具体）。
  assert.deepEqual(highlightSegments("这个损失函数不可导", ["损失", "损失函数"]), [
    { text: "这个", hit: false },
    { text: "损失函数", hit: true },
    { text: "不可导", hit: false },
  ]);
  // 多个词按出现顺序分段；一个词命中两次都染色；命中在行首 / 结尾不产生空片段。
  assert.deepEqual(highlightSegments("学习率太大时，学习率要减半", ["学习率", "减半"]), [
    { text: "学习率", hit: true },
    { text: "太大时，", hit: false },
    { text: "学习率", hit: true },
    { text: "要", hit: false },
    { text: "减半", hit: true },
  ]);
  assert.deepEqual(highlightSegments("没有命中的句子", ["不存在"]), [{ text: "没有命中的句子", hit: false }]);
  assert.deepEqual(highlightSegments("", ["词"]), []);
  // 空白关键词被忽略；大小写按原样匹配（界面写什么匹配什么）。
  assert.deepEqual(highlightSegments("Adam 优化器", ["  ", "Adam"]), [
    { text: "Adam", hit: true },
    { text: " 优化器", hit: false },
  ]);
});

test("anyHit 判断关键词是否至少命中一条字幕", () => {
  const cues = [{ text: "沿着负梯度方向" }, { text: "更新参数" }];
  assert.equal(anyHit(cues, ["梯度"]), true);
  assert.equal(anyHit(cues, ["动量"]), false);
  assert.equal(anyHit([], ["梯度"]), false);
});
