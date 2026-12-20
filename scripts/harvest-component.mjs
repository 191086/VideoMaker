/**
 * 收获门禁（PRD §5.4 收获管线的自动化编排，第三阶段）：新组件进入注册表前按序验证——
 *
 *   1. 契约检查（复用 component-registry 的登记链审计）
 *   2. 确定性渲染：同一 golden 帧渲染两次，PNG 字节一致（组件必须是 time 的纯函数——
 *      「相同输入得到相同画面」的契约由真实渲染验证，而不是靠自觉）
 *   3. 与视觉回归基线做像素比对（渲染输入与 visual 完全同一份 props；阈值同 visual 的
 *      0.1%——基线缺口或画面漂移在这里被抓）
 *
 * 这是人工评审跑的门禁（组件已经显式 apply 进工作区）；API 的 generate 通道在 staging
 * 里做编译与静态检查，不会执行到这里。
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
import { createRequire } from "node:module";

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
    // 与 visual-regression 完全同一份 props（场景 + 字幕 + 样式）：step 3 的基线比对
    // 只有在渲染输入一致时才成立。
    const props = JSON.parse(readFileSync(propsFile, "utf8"));
    const propsArg = `--props=${JSON.stringify(props)}`;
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
          propsArg,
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

// --- 3) 与视觉回归基线做像素比对 -------------------------------------------------
console.log("[3/3] 与视觉回归基线比对");
const baseline = path.join(goldenDir, "baselines", `${golden}.png`);
const harvestRender = path.join(goldenDir, "actual", `${golden}.harvest.0.png`);
if (!existsSync(baseline)) {
  fail(`缺少 baselines/${golden}.png——跑 pnpm --filter @videomaker/render visual -- --only=${golden} --update`);
} else if (!existsSync(harvestRender)) {
  fail("第 2 步没有产出渲染帧，无法比对基线");
} else {
  const require = createRequire(path.join(renderApp, "package.json"));
  const { PNG } = require("pngjs");
  const pixelmatch = require("pixelmatch");
  const actual = PNG.sync.read(readFileSync(harvestRender));
  const expected = PNG.sync.read(readFileSync(baseline));
  if (actual.width !== expected.width || actual.height !== expected.height) {
    fail(`基线尺寸不一致：${expected.width}x${expected.height} → ${actual.width}x${actual.height}`);
  } else {
    const diff = new PNG({ width: actual.width, height: actual.height });
    const mismatch = pixelmatch(actual.data, expected.data, diff.data, actual.width, actual.height, {
      threshold: 0.1,
      includeAA: false,
    });
    const ratio = mismatch / (actual.width * actual.height);
    // 与 visual-regression 同一阈值（0.1% 像素）：渲染管线版本一致时结果应当一致。
    if (ratio > 0.001) {
      fail(`与基线差异 ${(ratio * 100).toFixed(3)}% 像素——渲染结果变了，先跑 visual 确认是否有意变更`);
    } else {
      ok(`与基线一致（差异 ${(ratio * 100).toFixed(3)}% ≤ 0.1%）`);
    }
  }
}

if (failed) {
  console.log("\n门禁未通过：修复以上 FAIL 项后重跑。");
  process.exit(1);
}
console.log(`\n门禁通过：${type} 已满足收获管线的自动化检查，可以进入注册表供组合通道使用。`);
