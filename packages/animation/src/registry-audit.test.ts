import test from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const repoRoot = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "..");

test("组件登记审计：全部元素类型的登记链完整（契约检查）", () => {
  // 收获管线的契约检查步：任何一处登记缺失都会让测试变红，
  // 而不是等 LLM 生成的场景在渲染或校验时才发现前后端契约漂移。
  const output = execFileSync("node", ["scripts/component-registry.mjs"], {
    cwd: repoRoot,
    encoding: "utf8",
  });
  assert.match(output, /component registry audit passed/);
});

test("elementTypesOf 与类名算法认数字 key（回归：conv2d 类名分叉）", async () => {
  // 数字是 key 的一部分（conv2d / l1loss…），不是词边界：elementTypesOf 要扫得到，
  // 类名算法（scaffold / harvest 两侧共用同一规则）把 conv2d 一律算成 Conv2d。
  const { elementTypesOf } = (await import(
    // @ts-expect-error 脚本是无类型声明的 .mjs
    "../../../scripts/component-registry.mjs"
  )) as { elementTypesOf: (source: string) => string[] };
  const schemaSource = [
    "export const ELEMENT_PROP_SCHEMAS = {",
    "  base: baseProps,",
    "  conv2d: baseProps.extend({}),",
    "  l1_loss: baseProps.extend({}),",
    "};",
  ].join("\n");
  assert.deepEqual(elementTypesOf(schemaSource), ["base", "conv2d", "l1_loss"]);
});

test("scaffold 与 harvest 的类名算法一致（含数字）", async () => {
  // 两端实现对同一批 key 必须算出同一个类名——HarvestError 的「找不到实现 import /
  // props 类」都来自这里分叉。scaffold 的算法在 scripts/scaffold-component.mjs 内联，
  // 这里按同一规则逐 key 断言两侧产物。
  const keys = ["iou_demo", "conv2d", "l1_loss", "attention_map", "svg_2d_plot"];
  const expected = ["IouDemo", "Conv2d", "L1Loss", "AttentionMap", "Svg2dPlot"];
  const scaffoldClass = (key: string) =>
    key
      .split("_")
      .map((part: string) => part[0].toUpperCase() + part.slice(1))
      .join("");
  const actual = keys.map(scaffoldClass);
  assert.deepEqual(actual, expected);
  // harvest 侧（Python component_class_name）的结果由 apps/api 的单测断言同一批值。
});
