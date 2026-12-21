/**
 * 视觉回归：把 golden scenes 渲染为固定帧 PNG，与 baseline 做像素对比。
 *
 * 用法：
 *   pnpm --filter @videomaker/render visual            # 对比
 *   pnpm --filter @videomaker/render visual:update     # 更新 baseline（仅限生成 baseline 的容器环境）
 *   pnpm --filter @videomaker/render visual -- --only=curve_full
 *
 * 说明：
 * - baseline 与字体渲染环境相关，只在 Docker（Linux）容器里生成与更新；
 *   其他环境硬要覆盖需加 --force。
 * - Chrome / Skia 的像素输出与 CPU 架构相关，baseline 按架构分目录存放
 *   （golden/baselines/linux-amd64、golden/baselines/linux-arm64），
 *   运行时按 platform + process.arch 自动选择。
 * - 全量更新（无 --only）时会写 golden/baselines/<arch>/provenance.json，
 *   记录字体 / Chrome / Remotion 版本；容器内无法解析 worktree 的 .git，
 *   生成时请传 GIT_COMMIT=<生成时所在提交>（如 docker run -e GIT_COMMIT=...）。
 *   baseline 变更必须连同 provenance 一起提交。
 */

import { execFileSync, spawnSync } from "node:child_process";
import { copyFileSync, existsSync, mkdirSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";

import pixelmatch from "pixelmatch";
import { PNG } from "pngjs";

import { scenes } from "../golden/scenes.mjs";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const goldenDir = path.join(root, "golden");
// Docker / Debian 的 amd64 在 Node 里叫 x64；统一成 linux-amd64 / linux-arm64
const baselineId = `linux-${process.arch === "x64" ? "amd64" : process.arch}`;
const baselineDir = path.join(goldenDir, "baselines", baselineId);
const actualDir = path.join(goldenDir, "actual");
const propsDir = path.join(goldenDir, "props");
mkdirSync(baselineDir, { recursive: true });
mkdirSync(actualDir, { recursive: true });
mkdirSync(propsDir, { recursive: true });

const update = process.argv.includes("--update");
const force = process.argv.includes("--force");
const only = process.argv.find((arg) => arg.startsWith("--only="))?.slice("--only=".length);
const maxRatio = 0.001; // 0.1% 的像素

const inContainer = existsSync("/.dockerenv") || process.env.OCI_CONTAINER === "true";

if (update && !(process.platform === "linux" && inContainer) && !force) {
  console.error(
    [
      "拒绝更新 baseline：当前不在生成 baseline 的容器环境（Linux + Docker）里。",
      "baseline 与 Linux 字体环境绑定，在 macOS / 宿主机上更新会把另一套字体渲染烤进 baseline。",
      "请在开发容器内执行：scripts/services.sh exec pnpm --filter @videomaker/render visual:update",
      "确知风险时可用 --force 绕过此检查。",
    ].join("\n  "),
  );
  process.exit(1);
}

const runQuiet = (cmd, args) => {
  const r = spawnSync(cmd, args, { encoding: "utf8", cwd: root });
  return r.status === 0 ? (r.stdout ?? "").trim() : null;
};

function collectProvenance() {
  const provenance = {
    generatedAt: new Date().toISOString(),
    platform: `${process.platform}/${process.arch}`,
    inContainer,
  };

  provenance.gitSha = runQuiet("git", ["rev-parse", "HEAD"]) || process.env.GIT_COMMIT || null;

  const stix = runQuiet("fc-match", ["--format=%{family}|%{file}", "STIX Two Math"]);
  if (stix) provenance.fontStixTwoMath = stix;
  const songti = runQuiet("fc-match", ["--format=%{family}|%{file}", "Songti SC:lang=zh-cn"]);
  if (songti) provenance.fontSongtiFallback = songti;
  const inter = runQuiet("fc-match", ["--format=%{family}|%{file}", "Inter"]);
  if (inter) provenance.fontInter = inter;

  const chromeDir = path.join(root, "node_modules", ".remotion", "chrome-headless-shell");
  try {
    // 布局：<versionDir>/<arch>/chrome-headless-shell-<arch>/headless_shell；
    // 只向下遍历目录（目录里混有 VERSION 等文件），最多 4 层。
    const stack = [chromeDir];
    let binary = null;
    for (let depth = 0; depth < 4 && stack.length > 0 && binary === null; depth += 1) {
      const next = [];
      for (const dir of stack) {
        for (const entry of readdirSync(dir, { withFileTypes: true })) {
          if (entry.isFile() && (entry.name === "headless_shell" || entry.name === "chrome-headless-shell")) {
            binary = path.join(dir, entry.name);
            break;
          }
          if (entry.isDirectory()) next.push(path.join(dir, entry.name));
        }
        if (binary) break;
      }
      stack.length = 0;
      stack.push(...next);
    }
    if (!binary) throw new Error("layout not recognized");
    const versionDir = path.relative(chromeDir, path.dirname(binary)).split(path.sep)[0];
    provenance.chromeHeadlessShell = `${versionDir} (${runQuiet(binary, ["--version"]) ?? binary})`;
  } catch {
    provenance.chromeHeadlessShell = "not installed";
  }

  try {
    const require = createRequire(import.meta.url);
    for (const pkg of ["@remotion/renderer/package.json", "@remotion/cli/package.json", "remotion/package.json"]) {
      try {
        provenance.remotion = require(require.resolve(pkg, { paths: [path.join(root, "apps/render")] })).version;
        break;
      } catch {
        continue;
      }
    }
  } catch {
    provenance.remotion = null;
  }

  return provenance;
}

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

if (update && !only) {
  writeFileSync(
    path.join(baselineDir, "provenance.json"),
    JSON.stringify(collectProvenance(), null, 2) + "\n",
  );
  console.log(`  wrote baseline provenance: golden/baselines/${baselineId}/provenance.json`);
}

if (failed > 0) {
  console.error(`visual regression failed: ${failed}/${checked}`);
  process.exit(1);
}
console.log(`visual regression passed: ${checked}/${checked}`);
