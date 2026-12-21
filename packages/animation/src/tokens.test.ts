import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { test } from "node:test";
import raw from "../../scene-dsl/tokens/design-tokens.json" with { type: "json" };
import type { Scene } from "@videomaker/scene-dsl";
import {
  canvasOfFrame,
  createTokens,
  defaultFrameName,
  frameOfCanvas,
  resolveColor,
  resolveFontSize,
  resolveSceneTokens,
} from "./tokens.ts";

const WIDE = { width: 1920, height: 1080 };

/** 当前 DSL 版本：直接从 schema.ts 源码读取，升版本时不必改这里。 */
const DSL_VERSION = readFileSync(new URL("../../scene-dsl/src/schema.ts", import.meta.url), "utf8").match(
  /export const DSL_VERSION = "([^"]+)"/,
)?.[1] as string;

/** 与改造前散落在组件里的色值逐一对上：令牌基线不改变既有观感。 */
const LEGACY_COLORS: Record<string, string> = {
  background: "#0E1116",
  text: "#F9FAFB",
  soft: "#E5E7EB",
  label: "#CBD5E1",
  muted: "#94A3B8",
  panel: "#1F2937",
  inset: "#111827",
  border: "#334155",
  grid: "#475569",
  primary: "#3B82F6",
  accent: "#34D399",
  blue: "#60A5FA",
  warm: "#F59E0B",
  warmLight: "#FBBF24",
  danger: "#F87171",
  dangerLight: "#FCA5A5",
  warmTint: "#3A2E12",
};

test("画幅登记在令牌文件里：每个画幅都带自己的画布、安全区、分区与布局原型几何", () => {
  // 顶层令牌是默认的竖屏画幅；横屏 16:9 登记在 frames 里（PRD §5.8.1）。
  assert.equal(defaultFrameName(raw), "9:16");
  assert.deepEqual(Object.keys(raw.frames), ["16:9"]);
  const wide = raw.frames["16:9"];
  assert.deepEqual(wide.canvas, WIDE);
  assert.deepEqual(frameOfCanvas(raw), null);
  assert.deepEqual(frameOfCanvas(raw, WIDE), "16:9");
  assert.deepEqual(frameOfCanvas(raw, { width: 1000, height: 1000 }), null);
  // 结构与顶层一一对应（原型几何连子键都对应），渲染与物化按同一套键读取。
  for (const group of ["safeArea", "zones", "layouts"] as const) {
    assert.deepEqual(Object.keys(wide[group]).sort(), Object.keys(raw[group]).sort(), group);
  }
  for (const [name, spec] of Object.entries(raw.layouts)) {
    assert.deepEqual(Object.keys(wide.layouts[name as keyof typeof raw.layouts]).sort(), Object.keys(spec).sort(), name);
  }
  assert.ok(wide.safeArea.left + wide.safeArea.right < WIDE.width);
  assert.ok(wide.safeArea.top < wide.safeArea.bottom && wide.safeArea.bottom < WIDE.height);
  for (const [name, zone] of Object.entries(wide.zones)) {
    assert.ok(zone.x >= wide.safeArea.left, name);
    assert.ok(zone.x + zone.width <= WIDE.width - wide.safeArea.right, name);
    assert.ok(zone.y + zone.height <= WIDE.height, name);
  }
  // 字幕区在安全区下方：那一带给字幕留着。
  assert.ok(wide.zones.subtitle.y >= wide.safeArea.bottom);
  assert.deepEqual(canvasOfFrame(raw), raw.canvas);
  assert.deepEqual(canvasOfFrame(raw, "16:9"), WIDE);
  assert.deepEqual(canvasOfFrame(raw, "4:3"), raw.canvas);
});

test("给出画布时按画幅切换画布、安全区、分区与原型几何，配色与字阶仍由样式预设决定", () => {
  const portrait = createTokens(raw);
  assert.equal(portrait.frame, "9:16");
  assert.deepEqual(portrait.layouts, raw.layouts);
  const wide = createTokens(raw, undefined, WIDE);
  assert.equal(wide.frame, "16:9");
  assert.deepEqual(wide.canvas, WIDE);
  assert.deepEqual(wide.safeArea, { left: 96, right: 96, top: 48, bottom: 912 });
  assert.deepEqual(wide.layouts, raw.frames["16:9"].layouts);
  assert.equal(wide.layouts.pipeline.direction, "right");
  assert.equal(portrait.layouts.pipeline.direction, "down");
  const preset = { palette: "violet", fontScale: 1.1, motion: "normal" } as const;
  const violet = createTokens(raw, preset, WIDE);
  assert.equal(violet.frame, "16:9");
  assert.equal(violet.color.accent, "#A78BFA");
  assert.deepEqual(violet.type, createTokens(raw, preset).type);
  // 没登记的画布尺寸回退到默认画幅的几何。
  assert.deepEqual(createTokens(raw, undefined, { width: 1000, height: 1000 }).canvas, portrait.canvas);
});

test("默认令牌复现改造前的硬编码色值", () => {
  const tokens = createTokens(raw);
  assert.equal(tokens.palette, "emerald");
  for (const [name, value] of Object.entries(LEGACY_COLORS)) {
    assert.equal(tokens.color[name as keyof typeof tokens.color], value, name);
  }
  assert.deepEqual(tokens.type, tokens.typeBase);
  assert.equal(tokens.typeBase.title, 56);
  assert.equal(tokens.typeBase.tick, 20);
});

test("更换配色后所有强调色令牌整体切换，静态色不变", () => {
  const emerald = createTokens(raw, { palette: "emerald", fontScale: 1, motion: "normal" });
  const violet = createTokens(raw, { palette: "violet", fontScale: 1, motion: "normal" });
  assert.equal(violet.color.accent, "#A78BFA");
  assert.equal(violet.color.danger, "#FB7185");
  assert.equal(violet.color.text, emerald.color.text);
  assert.equal(violet.color.background, emerald.color.background);
  for (const palette of Object.keys(raw.palettes) as (keyof typeof raw.palettes)[]) {
    const tokens = createTokens(raw, { palette, fontScale: 1, motion: "normal" });
    assert.deepEqual(Object.keys(tokens.color), Object.keys(raw.color), palette);
  }
});

test("字阶按字号缩放换算并取整，基础字阶不变", () => {
  const tokens = createTokens(raw, { palette: "emerald", fontScale: 1.1, motion: "normal" });
  assert.equal(tokens.type.title, 62);
  assert.equal(tokens.typeBase.title, 56);
  // .5 远离零，与 Python 侧的取整一致。
  const half = createTokens(raw, { palette: "emerald", fontScale: 1.15, motion: "normal" });
  assert.equal(half.type.callout, 39);
  assert.equal(half.type.label, 35);
});

test("非法预设回退到默认值", () => {
  const fallback = createTokens(raw, { palette: "hologram" as never, fontScale: Number.NaN, motion: "normal" });
  assert.equal(fallback.palette, "emerald");
  assert.equal(fallback.fontScale, 1);
  assert.deepEqual(fallback.type, createTokens(raw).type);
});

test("令牌名解析为具体值，具体值原样透传", () => {
  const tokens = createTokens(raw);
  assert.equal(resolveColor("muted", tokens), "#94A3B8");
  assert.equal(resolveColor("#ABCDEF", tokens), "#ABCDEF");
  assert.equal(resolveColor("none", tokens), "none");
  assert.equal(resolveColor("constructor", tokens), "constructor");
  assert.equal(resolveColor(undefined, tokens), undefined);
  assert.equal(resolveFontSize("title", tokens), 56);
  assert.equal(resolveFontSize(48, tokens), 48);
  assert.equal(resolveFontSize("huge", tokens), undefined);
});

test("场景里的令牌引用整体解析：元素颜色、字号与画布背景", () => {
  const tokens = createTokens(raw, { palette: "violet", fontScale: 1.1, motion: "normal" });
  const scene: Scene = {
    dsl_version: DSL_VERSION as Scene["dsl_version"],
    scene_id: "s",
    title: "标题",
    duration: 5,
    canvas: { width: 1080, height: 1920, background: "background" },
    style: { palette: "violet", fontScale: 1.1, motion: "normal" },
    elements: [
      { id: "t", type: "text", props: { x: 0, y: 0, width: 100, height: 40, text: "你好", color: "accent", fontSize: "title" } },
      { id: "m", type: "matrix", props: { x: 0, y: 0, width: 100, height: 100, values: [[1]], fill: "#123456", bracketColor: "muted" } },
      { id: "a", type: "arrow", props: { x: 0, y: 0, x1: 0, y1: 0, x2: 10, y2: 10, stroke: "none", head: "end" } },
    ],
    animations: [],
    transition: { type: "none", duration: 0 },
  };

  const resolved = resolveSceneTokens(scene, tokens);
  assert.equal(resolved.canvas.background, "#0E1116");
  const [text, matrix, arrow] = resolved.elements;
  assert.equal(text.type, "text");
  if (text.type === "text") {
    assert.equal(text.props.color, "#A78BFA");
    assert.equal(text.props.fontSize, 62);
  }
  if (matrix.type === "matrix") {
    assert.equal(matrix.props.bracketColor, "#94A3B8");
    assert.equal(matrix.props.fill, "#123456");
  }
  if (arrow.type === "arrow") assert.equal(arrow.props.stroke, "none");
  // 输入场景不被修改。
  assert.equal(scene.elements[0]?.props.color, "accent");
  assert.equal(scene.canvas.background, "background");
});

test("同一份场景换一套令牌，解析结果整体变化", () => {
  const scene: Scene = {
    dsl_version: DSL_VERSION as Scene["dsl_version"],
    scene_id: "s",
    title: "标题",
    duration: 5,
    canvas: { width: 1080, height: 1920, background: "background" },
    elements: [
      {
        id: "c",
        type: "function_curve",
        props: {
          x: 0, y: 0, width: 100, height: 100, xMin: 0, xMax: 1, yMin: 0, yMax: 1,
          points: [{ x: 0, y: 0 }, { x: 1, y: 1 }], smooth: false, areaFill: false,
          stroke: "accent", fill: "danger",
        },
      },
    ],
    animations: [],
    transition: { type: "none", duration: 0 },
  };
  const strokes = (palette: "emerald" | "amber") => {
    const first = resolveSceneTokens(scene, createTokens(raw, { palette, fontScale: 1, motion: "normal" })).elements[0];
    assert.ok(first?.type === "function_curve");
    return first.props.stroke;
  };
  assert.equal(strokes("emerald"), "#34D399");
  assert.equal(strokes("amber"), "#FBBF24");
});

test("渲染代码不出现脱离令牌的硬编码视觉值", () => {
  // 只检查进入成片的代码；SceneRenderer 里的选框颜色属于编辑器 UI，不在视频画面内。
  // components/ 目录自动扫描，新增组件无需在这里登记。
  const files = [
    ...readdirSync(new URL("components/", import.meta.url)).map((name) => `components/${name}`),
    "subtitles.tsx",
    "layouts.ts",
    "text-metrics.ts",
    "scale.ts",
    "image-fit.ts",
    "subtitle-style.ts",
  ];
  for (const file of files) {
    const source = readFileSync(new URL(file, import.meta.url), "utf8");
    assert.equal(/#[0-9a-fA-F]{3,8}\b/.test(source), false, `${file} 含硬编码色值`);
    assert.equal(/fontSize=\{\d+\}/.test(source), false, `${file} 含硬编码字号`);
    assert.equal(/fontSize:\s*\d+[,}]/.test(source), false, `${file} 含硬编码字号`);
  }
});
