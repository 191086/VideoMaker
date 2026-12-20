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
