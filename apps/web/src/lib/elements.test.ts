import assert from "node:assert/strict";
import { test } from "node:test";
import { canReorder, reorderElement } from "./elements.ts";

const ids = (items: { id: string }[]) => items.map((item) => item.id).join("");
const scene = ["a", "b", "c", "d"].map((id) => ({ id }));

test("上下移一层只挪选中的元素，其余元素的相对顺序不变", () => {
  assert.equal(ids(reorderElement(scene, "b", "forward")), "acbd");
  assert.equal(ids(reorderElement(scene, "b", "backward")), "bacd");
  assert.equal(ids(reorderElement(scene, "d", "backward")), "abdc");
  // 中间的元素置顶 / 置底。
  assert.equal(ids(reorderElement(scene, "b", "front")), "acdb");
  assert.equal(ids(reorderElement(scene, "c", "back")), "cabd");
  // 输入不被修改。
  assert.equal(ids(scene), "abcd");
});

test("已经贴边时原样返回，找不到的 id 也不报错", () => {
  assert.equal(ids(reorderElement(scene, "a", "backward")), "abcd");
  assert.equal(ids(reorderElement(scene, "a", "back")), "abcd");
  assert.equal(ids(reorderElement(scene, "d", "forward")), "abcd");
  assert.equal(ids(reorderElement(scene, "d", "front")), "abcd");
  assert.equal(ids(reorderElement(scene, "zzz", "front")), "abcd");
  assert.deepEqual(reorderElement([], "a", "front"), []);
});

test("能否再挪一层：贴边时不能，只有一个元素时哪个方向都不能", () => {
  assert.equal(canReorder(0, 4, "backward"), false);
  assert.equal(canReorder(0, 4, "forward"), true);
  assert.equal(canReorder(3, 4, "forward"), false);
  assert.equal(canReorder(3, 4, "back"), true);
  assert.equal(canReorder(1, 1, "front"), false);
  assert.equal(canReorder(-1, 4, "front"), false);
});
