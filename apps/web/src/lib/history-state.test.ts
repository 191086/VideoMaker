import assert from "node:assert/strict";
import { test } from "node:test";
import {
  applyHistoryStep,
  describeHistoryJump,
  historyEntries,
  initialHistory,
  jumpHistory,
  redoHistory,
  undoHistory,
  type HistoryState,
} from "./history-state.ts";

/** 依次执行 steps（每步把计数 +1），得到做了 n 步操作之后的历史状态。 */
function after(steps: string[], limit = 50): HistoryState<number> {
  let state = initialHistory<number>(0);
  let value = 0;
  for (const label of steps) {
    value += 1;
    state = applyHistoryStep(state, value, label, limit);
  }
  return state;
}

test("每步操作记录说明，当前位置是最后一步之后的状态", () => {
  const state = after(["标题", "旁白", "字幕"]);
  assert.equal(state.present, 3);
  assert.deepEqual(
    historyEntries(state).map((entry) => [entry.index, entry.label, entry.done]),
    [
      [1, "标题", true],
      [2, "旁白", true],
      [3, "字幕", true],
    ],
  );
});

test("撤销与重做互为逆操作，被撤销的操作标为未生效", () => {
  const state = undoHistory(undoHistory(after(["a", "b", "c"])));
  assert.equal(state.present, 1);
  assert.deepEqual(
    historyEntries(state).map((entry) => [entry.index, entry.done]),
    [
      [1, true],
      [2, false],
      [3, false],
    ],
  );
  assert.equal(redoHistory(redoHistory(state)).present, 3);
  const empty = initialHistory(0);
  assert.equal(undoHistory(empty), empty);
  assert.equal(redoHistory(empty), empty);
});

test("跳到任意一步之后：回退与连续撤销等价，前进与连续重做等价", () => {
  const state = after(["a", "b", "c", "d"]);
  // useHistory 的撤销 / 重做就是跳到相邻的一步，两种写法必须得到同一个状态。
  assert.deepEqual(jumpHistory(state, 3), undoHistory(state));
  assert.deepEqual(jumpHistory(undoHistory(state), 4), redoHistory(undoHistory(state)));
  const back = jumpHistory(state, 1);
  assert.equal(back.present, 1);
  assert.deepEqual(back.labels, ["a"]);
  // 回退后 future 里的状态按「离当前最近」排列，重做两次应回到第 3 步之后。
  assert.equal(redoHistory(redoHistory(back)).present, 3);
  assert.deepEqual(
    historyEntries(back).map((entry) => entry.done),
    [true, false, false, false],
  );
  // 越界与原地跳转不改变状态。
  assert.equal(jumpHistory(state, 4), state);
  assert.equal(jumpHistory(state, -1), state);
  assert.equal(jumpHistory(state, 99).present, 4);

  // 先回退再前进：前进等价于多次重做。
  const partial = jumpHistory(state, 2);
  const forward = jumpHistory(partial, 3);
  assert.equal(forward.present, 3);
  assert.deepEqual(forward.labels, ["a", "b", "c"]);
  assert.equal(jumpHistory(partial, 4).present, 4);
  // 前进越过现有的重做记录时停在最新状态。
  assert.equal(jumpHistory(partial, 10).present, 4);
});

test("撤销之后再做新操作，会丢弃原来的重做分支", () => {
  const state = after(["a", "b", "c"]);
  const undone = undoHistory(state);
  const branched = applyHistoryStep(undone, 99, "新操作", 50);
  assert.equal(branched.present, 99);
  assert.deepEqual(branched.labels, ["a", "b", "新操作"]);
  assert.equal(branched.future.length, 0);
});

test("导航说明：一步的回退 / 前进写成撤销 / 重做，多步写明到达的位置", () => {
  const state = after(["编辑场景", "渲染片段", "调整顺序", "修改旁白"]);
  // 撤销一步：写被撤销的那步操作。
  assert.deepEqual(describeHistoryJump(state, 3), { action: "undo", label: "修改旁白" });
  // 从第 1 步之后重做一步：写被重做的那步操作。
  const back = jumpHistory(state, 1);
  assert.deepEqual(describeHistoryJump(back, 2), { action: "redo", label: "渲染片段" });
  // 跨多步：写到达的位置。
  assert.deepEqual(describeHistoryJump(state, 0), { action: "jump", label: "回到最初状态" });
  assert.deepEqual(describeHistoryJump(state, 1), { action: "jump", label: "回到第 1 步之后" });
  assert.deepEqual(describeHistoryJump(back, 4), { action: "jump", label: "回到第 4 步之后" });
});

test("历史上限：超出 limit 的旧操作被丢弃，标签与状态保持对齐", () => {
  const state = after(["1", "2", "3", "4", "5"], 3);
  assert.deepEqual(state.labels, ["3", "4", "5"]);
  assert.equal(state.past.length, 3);
  assert.equal(undoHistory(undoHistory(undoHistory(state))).present, 2);
});
