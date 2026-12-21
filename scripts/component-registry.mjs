/**
 * 组件契约检查（PRD §5.4 收获管线的「契约检查」步）：扫一遍新组件的全部登记点，
 * 报出缺失项——收获管线在登记前后各跑一次，人工开发的组件也一样。
 *
 * 用法：
 *   node scripts/component-registry.mjs            # 审计全部元素类型，缺失则 exit 1
 *   node scripts/component-registry.mjs code      # 只看一个类型
 *
 * auditRegistry 也被 node:test 直接加载（registry audit 测试），保持无第三方依赖。
 */

import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

/** 读仓库文件（相对仓库根）；文件不存在返回 null（由调用方报告）。 */
function read(relativePath) {
  try {
    return readFileSync(path.join(repoRoot, relativePath), "utf8");
  } catch {
    return null;
  }
}

/** 提取 `{ ... }` 块文本（从包含 anchor 的行起，到首个只含 `}` 的行）。 */
function blockOf(source, anchor) {
  const start = source.indexOf(anchor);
  if (start < 0) return null;
  const end = source.indexOf("\n}", start);
  return end < 0 ? null : source.slice(start, end);
}

/** ELEMENT_PROP_SCHEMAS 的键（元素类型的单一事实来源）。 */
export function elementTypesOf(schemaSource) {
  const block = blockOf(schemaSource, "export const ELEMENT_PROP_SCHEMAS = {");
  if (!block) return [];
  // key 允许数字（conv2d / l1loss …）：与 scaffold 的 key 校验 [a-z][a-z0-9_]* 一致。
  return [...block.matchAll(/^  ([a-z0-9_]+): /gm)].map((match) => match[1]);
}

/**
 * 审计一个元素类型的登记链。返回缺失项列表（空 = 通过）。
 * 登记点与 AGENTS.md「新增元素组件需登记」的清单一致；脚本化之后手工遗漏会在
 * 测试与 CI 里暴露，而不是等到 LLM 生成的场景渲染失败。
 */
export function auditElement(files, type) {
  const missing = [];
  const add = (what) => missing.push(what);

  const schema = files["packages/scene-dsl/src/schema.ts"];
  if (schema === null) {
    add("packages/scene-dsl/src/schema.ts（读不到）");
    return missing;
  }
  if (!new RegExp(`^  ${type}: `, "m").test(schema)) {
    add("scene-dsl/schema.ts：ELEMENT_PROP_SCHEMAS 没有该 props Schema");
  }
  if (!schema.includes(`type: z.literal("${type}")`)) {
    add("scene-dsl/schema.ts：elementSchema 联合没有该类型的分支");
  }
  if (!files["packages/animation/src/builtins.ts"]?.includes(`registerElement("${type}"`)) {
    add("animation/builtins.ts：没有 registerElement 注册");
  }

  const python = files["apps/api/app/schemas/scene.py"];
  if (python === null) {
    add("apps/api/app/schemas/scene.py（读不到）");
    return missing;
  }
  if (!new RegExp(`^    "${type}": \\w+Props,`, "m").test(python)) {
    add("api/schemas/scene.py：ELEMENT_PROP_MODELS 没有登记");
  }

  if (!files["apps/api/app/services/catalog.py"]?.includes(`"${type}": {`)) {
    add("api/services/catalog.py：ELEMENT_CATALOG 没有给 LLM 的目录条目");
  }
  // 清单在 Python 源码里可能跨行字符串拼接：每份「- 可用元素类型：」清单的短窗口内都要有该类型。
  // 不锚定前缀会把「components 从可用元素类型里挑」这类说明文字也算进来。
  const prompts = files["apps/api/app/services/prompts.py"];
  const listStarts = [];
  if (prompts) {
    let index = prompts.indexOf('"- 可用元素类型：');
    while (index >= 0) {
      listStarts.push(index);
      index = prompts.indexOf('"- 可用元素类型：', index + 1);
    }
  }
  if (listStarts.length === 0 || !listStarts.every((start) => prompts.slice(start, start + 400).includes(type))) {
    add("api/services/prompts.py：「可用元素类型」清单没有包含该类型");
  }

  // 布局 lint 的类型集合：盒状元素进容器集合（重叠检查按容器处理）、线状/标注元素在豁免集合、
  // 文字类型（text / formula）在文字集合（容器内部叠加豁免 + 字号与溢出检查）。
  const containerPy = blockOf(files["apps/api/app/services/layouts.py"] ?? "", "_CONTAINER_TYPES = {") ?? "";
  const exemptPy = (files["apps/api/app/services/layouts.py"] ?? "").match(/_EXEMPT_OVERLAP = \{[^}]*\}/)?.[0] ?? "";
  const textPy = (files["apps/api/app/services/layouts.py"] ?? "").match(/_TEXT_TYPES = \{[^}]*\}/)?.[0] ?? "";
  const containerTs = (files["packages/animation/src/layouts.ts"] ?? "").match(
    /const CONTAINER_TYPES = new Set\(\[[^\]]*\]\)/,
  )?.[0] ?? "";
  const exemptTs = (files["packages/animation/src/layouts.ts"] ?? "").match(
    /const EXEMPT_OVERLAP = new Set\(\[[^\]]*\]\)/,
  )?.[0] ?? "";
  const textTs = (files["packages/animation/src/layouts.ts"] ?? "").match(
    /const TEXT_TYPES = new Set\(\[[^\]]*\]\)/,
  )?.[0] ?? "";
  for (const [side, known] of [
    ["layouts.py", containerPy.includes(`"${type}"`) || exemptPy.includes(`"${type}"`) || textPy.includes(`"${type}"`)],
    ["layouts.ts", containerTs.includes(`"${type}"`) || exemptTs.includes(`"${type}"`) || textTs.includes(`"${type}"`)],
  ]) {
    if (!known) {
      add(`${side}：不在容器 / 豁免 / 文字任一集合（布局 lint 不知道怎么处理它）`);
    }
  }
  return missing;
}

/** 审计全部元素类型；返回 [{type, missing}]，只含有缺失的条目。 */
export function auditRegistry(files = defaultFiles()) {
  const schema = files["packages/scene-dsl/src/schema.ts"];
  if (schema === null) {
    return [{ type: "(schema)", missing: ["packages/scene-dsl/src/schema.ts 读不到"] }];
  }
  return elementTypesOf(schema)
    .map((type) => ({ type, missing: auditElement(files, type) }))
    .filter((entry) => entry.missing.length > 0);
}

function defaultFiles() {
  const paths = [
    "packages/scene-dsl/src/schema.ts",
    "packages/animation/src/builtins.ts",
    "packages/animation/src/layouts.ts",
    "apps/api/app/schemas/scene.py",
    "apps/api/app/services/catalog.py",
    "apps/api/app/services/prompts.py",
    "apps/api/app/services/layouts.py",
  ];
  return Object.fromEntries(paths.map((p) => [p, read(p)]));
}

// CLI 入口：node scripts/component-registry.mjs [type]
if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const files = defaultFiles();
  const only = process.argv[2];
  const schema = files["packages/scene-dsl/src/schema.ts"];
  const types = only ? [only] : elementTypesOf(schema ?? "");
  let failed = 0;
  for (const type of types) {
    const missing = auditElement(files, type);
    if (missing.length === 0) {
      console.log(`  ok   ${type}`);
    } else {
      failed += 1;
      console.log(`  FAIL ${type}`);
      for (const item of missing) console.log(`       - ${item}`);
    }
  }
  if (failed > 0) process.exitCode = 1;
  console.log(failed === 0 ? `component registry audit passed: ${types.length}/${types.length}` : `${failed} component(s) failed`);
}
