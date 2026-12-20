/**
 * 视觉回归：把 golden scenes 渲染为固定帧 PNG，与 baseline 做像素对比。
 *
 * 用法：
 *   pnpm --filter @videomaker/render visual            # 对比
 *   pnpm --filter @videomaker/render visual:update     # 更新 baseline
 *   pnpm --filter @videomaker/render visual -- --only=curve_full
 *
 * 说明：baseline 与字体渲染环境相关，换机器/换字体后先跑 visual:update。
 */

import { execFileSync } from "node:child_process";
import { copyFileSync, existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import pixelmatch from "pixelmatch";
import { PNG } from "pngjs";

import { scenes } from "../golden/scenes.mjs";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const goldenDir = path.join(root, "golden");
const baselineDir = path.join(goldenDir, "baselines");
const actualDir = path.join(goldenDir, "actual");
const propsDir = path.join(goldenDir, "props");
mkdirSync(baselineDir, { recursive: true });
mkdirSync(actualDir, { recursive: true });
mkdirSync(propsDir, { recursive: true });

const update = process.argv.includes("--update");
const only = process.argv.find((arg) => arg.startsWith("--only="))?.slice("--only=".length);
const maxRatio = 0.001; // 0.1% 的像素

let failed = 0;
let checked = 0;

for (const item of scenes) {
  if (only && item.name !== only) continue;
  checked += 1;
  const propsPath = path.join(propsDir, `${item.name}.json`);
  const actualPath = path.join(actualDir, `${item.name}.png`);
  const baselinePath = path.join(baselineDir, `${item.name}.png`);

  // 场景本身，加上场景自己的字幕条目与字幕样式（有则渲染字幕层）。
  writeFileSync(propsPath, JSON.stringify({ scene: item.scene, subtitles: item.subtitles, subtitleStyle: item.subtitleStyle }, null, 2));
  execFileSync(
    "pnpm",
    [
      "exec",
      "remotion",
      "still",
      "src/index.ts",
      "Scene",
      actualPath,
      `--props=${propsPath}`,
      `--frame=${item.frame}`,
      "--scale=0.5",
      "--log=error",
      "--overwrite",
    ],
    { cwd: root, stdio: "inherit" },
  );

  if (update || !existsSync(baselinePath)) {
    copyFileSync(actualPath, baselinePath);
    console.log(`  ${update ? "updated" : "created"} baseline: ${item.name}`);
    continue;
  }

  const actual = PNG.sync.read(readFileSync(actualPath));
  const expected = PNG.sync.read(readFileSync(baselinePath));
  if (actual.width !== expected.width || actual.height !== expected.height) {
    failed += 1;
    console.log(
      `  FAIL ${item.name}: size changed ${expected.width}x${expected.height} → ${actual.width}x${actual.height}`,
    );
    continue;
  }

  const diff = new PNG({ width: actual.width, height: actual.height });
  const mismatch = pixelmatch(actual.data, expected.data, diff.data, actual.width, actual.height, {
    threshold: 0.1,
    includeAA: false,
  });
  const ratio = mismatch / (actual.width * actual.height);
  if (ratio > maxRatio) {
    failed += 1;
    writeFileSync(path.join(actualDir, `${item.name}.diff.png`), PNG.sync.write(diff));
    console.log(`  FAIL ${item.name}: ${(ratio * 100).toFixed(3)}% pixels differ`);
  } else {
    console.log(`  ok   ${item.name}: ${(ratio * 100).toFixed(3)}%`);
  }
}

if (checked === 0) {
  console.error(`no golden scene matched${only ? `: ${only}` : ""}`);
  process.exit(1);
}
if (failed > 0) {
  console.error(`visual regression failed: ${failed}/${checked}`);
  process.exit(1);
}
console.log(`visual regression passed: ${checked}/${checked}`);
