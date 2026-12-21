import assert from "node:assert/strict";
import { test } from "node:test";
import { EMPTY_PLAN, PLAN_SECTION_LABELS, clampDuration, mergeSection, planDiffers, sanitizePlan } from "./plan.ts";
import type { Plan } from "./types.ts";

function plan(patch: Partial<Plan>): Plan {
  return { ...EMPTY_PLAN, ...patch };
}

test("策划的每个部分都有中文名，与后端的 PLAN_SECTION_LABELS 一致", () => {
  assert.deepEqual(Object.keys(PLAN_SECTION_LABELS).sort(), ["core_points", "hook", "narrative_logic", "outline", "title", "visual_suggestions"]);
});

test("局部重新生成只替换指定的部分", () => {
  const before = plan({ title: "原标题", hook: "原钩子", target_duration: 90, outline: [{ title: "开场", goal: "抛出问题" }] });
  const after = mergeSection(before, "hook", "新钩子");
  assert.equal(after.hook, "新钩子");
  assert.equal(after.title, "原标题");
  assert.equal(after.target_duration, 90);
  assert.deepEqual(after.outline, before.outline);
  // 原对象不被改动。
  assert.equal(before.hook, "原钩子");
});

test("提交前整理：去掉空项与多余空白、截断超长内容", () => {
  const cleaned = sanitizePlan(
    plan({
      title: "  手写标题  ",
      core_points: [" 观点一 ", "", "观点二".repeat(200), "观点三"],
      outline: [{ title: "  ", goal: "没有标题" }, { title: " 开场 ", goal: " 抛出问题 " }],
      visual_suggestions: Array.from({ length: 20 }, (_, i) => `建议 ${i}`),
      narrative_logic: "  第一段。\n\n第二段。  ",
    }),
  );
  assert.equal(cleaned.title, "手写标题");
  assert.deepEqual(cleaned.core_points.slice(0, 1), ["观点一"]);
  assert.equal(cleaned.core_points[1].length, 200);
  assert.equal(cleaned.core_points.length, 3);
  // 没有标题的结构条目被丢掉，其余去掉首尾空白。
  assert.deepEqual(cleaned.outline, [{ title: "开场", goal: "抛出问题" }]);
  assert.equal(cleaned.visual_suggestions.length, 8);
  assert.equal(cleaned.narrative_logic, "第一段。\n\n第二段。");
});

test("预计时长限制在合理范围", () => {
  assert.equal(clampDuration(45), 45);
  assert.equal(clampDuration(59.6), 60);
  assert.equal(clampDuration(5), 10);
  assert.equal(clampDuration(5000), 600);
  assert.equal(clampDuration(Number.NaN), 60);
  assert.equal(sanitizePlan(plan({ target_duration: 5 })).target_duration, 10);
});

test("草稿与已保存内容的比较按整理后的内容算", () => {
  const saved = plan({ title: "标题", core_points: ["观点一", "观点二"] });
  assert.equal(planDiffers(saved, plan({ title: "标题", core_points: ["观点一", "观点二"] })), false);
  // 只多了首尾空白或一个空行，不算改动，不会触发保存。
  assert.equal(planDiffers(saved, plan({ title: " 标题 ", core_points: ["观点一", " ", "观点二"] })), false);
  assert.equal(planDiffers(saved, plan({ title: "新标题", core_points: ["观点一", "观点二"] })), true);
  assert.equal(planDiffers(null, saved), true);
});

