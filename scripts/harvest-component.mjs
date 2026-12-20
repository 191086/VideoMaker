/**
 * 收获门禁（PRD §5.4 收获管线的自动化编排，第三阶段）：新组件进入注册表前按序验证——
 *
 *   1. 契约检查（复用 component-registry 的登记链审计）
 *   2. 确定性渲染：同一 golden 帧渲染两次，PNG 字节一致（组件必须是 time 的纯函数——
 *      「相同输入得到相同画面」的契约由真实渲染验证，而不是靠自觉）
 *   3. golden 基线存在（视觉回归已钉住该组件的画面）
 *
 * 用法：
 *   node scripts/harvest-component.mjs <type> [golden]
 *
 * golden 缺省等于组件类型名。全部通过打印「门禁通过」并退出 0；任何一步失败退出 1，
 * 输出里会指明下一步该修什么。
 */

import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const renderApp = path.join(repoRoot, "apps", "render");

const [type, goldenArg] = process.argv.slice(2);
if (!type) {
  console.error("用法：node scripts/harvest-component.mjs <组件类型> [golden 场景名]");
  process.exit(1);
}
const golden = goldenArg ?? type;

let failed = false;
const fail = (message) => {
  failed = true;
  console.log(`  FAIL ${message}`);
};
const ok = (message) => console.log(`  ok   ${message}`);

// --- 1) 契约检查：登记链完整 -------------------------------------------------
console.log("[1/3] 契约检查（登记链）");
let audit = "";
try {
  audit = execFileSync("node", ["scripts/component-registry.mjs", type], {
    cwd: repoRoot,
    encoding: "utf8",
    stdio: ["ignore", "pipe", "pipe"],
  });
} catch (error) {
  // audit 对失败的类型以非零码退出：输出里已有 FAIL 详情，这里汇总即可。
  audit = String(error.stdout ?? "");
  console.log(audit.trim());
}
if (audit.includes("FAIL")) {
  fail("登记链不完整（见上方 audit 输出）——先补齐再走门禁");
} else {
  ok(audit.trim().split("\n")[0]);
}

// --- 2) 确定性渲染：同帧两次渲染字节一致 ---------------------------------------
console.log("[2/3] 确定性渲染（同一 golden 帧渲染两次）");
const sceneSource = readFileSync(path.join(renderApp, "golden", "scenes.mjs"), "utf8");
// 场景定义两种写法都认：对象字面量 name: "x" 与块内 const name = "x"。
const sceneDefined =
  sceneSource.includes(`name: "${golden}"`) || sceneSource.includes(`const name = "${golden}"`);
if (!sceneDefined) {
  fail(`apps/render/golden/scenes.mjs 里没有 golden 场景 "${golden}"——先定义它`);
}

const propsPath = path.join(renderApp, "golden", "props", `${golden}.harvest.json`);
const goldenDir = path.join(renderApp, "golden");
const digests = [];
if (!failed) {
  const { scenes } = await import(path.join(renderApp, "golden", "scenes.mjs"));
  const scene = scenes.find((item) => item.name === golden);
  const propsFile = path.join(renderApp, "golden", "props", `${golden}.json`);
  if (!existsSync(propsFile)) {
    // visual-regression 首跑会生成；这里直接复用它的 props 形态。
    fail("golden 的 props 尚未生成——先跑一次 pnpm --filter @videomaker/render visual");
  } else {
    const props = JSON.parse(readFileSync(propsFile, "utf8"));
    // harvest 不带字幕样式等额外通道，只渲染场景本体（确定性检查只关心组件本身）。
    for (let run = 0; run < 2; run += 1) {
      const out = path.join(goldenDir, "actual", `${golden}.harvest.${run}.png`);
      execFileSync(
        "pnpm",
        [
          "exec",
          "remotion",
          "still",
          "src/index.ts",
          "Scene",
          out,
          `--props=${JSON.stringify({ scene: props.scene, subtitles: [], subtitleStyle: null })}`,
          `--frame=${scene.frame}`,
          "--scale=0.5",
          "--log=error",
          "--overwrite",
        ],
        { cwd: renderApp, stdio: "inherit" },
      );
      digests.push(createHash("sha256").update(readFileSync(out)).digest("hex"));
    }
    if (digests[0] === digests[1]) {
      ok(`两次渲染字节一致（sha256 ${digests[0].slice(0, 12)}…）`);
    } else {
      fail("两次渲染不一致——组件不是 time 的纯函数（检查随机数 / 当前时间 / 外部状态）");
    }
  }
}

// --- 3) golden 基线存在 --------------------------------------------------------
console.log("[3/3] 视觉回归基线");
const baseline = path.join(goldenDir, "baselines", `${golden}.png`);
if (existsSync(baseline)) {
  ok(`baselines/${golden}.png 已存在`);
} else {
  fail(`缺少 baselines/${golden}.png——跑 pnpm --filter @videomaker/render visual -- --only=${golden} --update`);
}

if (failed) {
  console.log("\n门禁未通过：修复以上 FAIL 项后重跑。");
  process.exit(1);
}
console.log(`\n门禁通过：${type} 已满足收获管线的自动化检查，可以进入注册表供组合通道使用。`);
