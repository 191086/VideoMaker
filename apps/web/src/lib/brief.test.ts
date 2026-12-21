import assert from "node:assert/strict";
import { test } from "node:test";
import {
  BRIEF_FIELD_LABELS,
  INPUT_KINDS,
  clampDuration,
  emptyBrief,
  briefDiffers,
  briefDraftOf,
  explicitFields,
  extractionInput,
  initialBrief,
  MAX_TARGET_DURATION,
  mergeExtraction,
  sanitizeBrief,
  setBriefField,
  SUPPORTED_RATIOS,
} from "./brief.ts";
import type { Origins } from "./brief.ts";
import type { Brief, BriefField, InputKind } from "./types.ts";

const inferred: Origins = { topic: "inferred", audience: "inferred", target_duration: "inferred", focus_points: "inferred", tone: "inferred", aspect_ratio: "inferred" };

test("输入类型覆盖 PRD §5.2.1 列出的几种（论文 PDF 由后端 Docling 解析）", () => {
  assert.deepEqual(
    INPUT_KINDS.map((kind) => kind.value).sort(),
    (["code", "formula", "markdown", "paper", "script", "text", "topic", "txt"] as InputKind[]).sort(),
  );
  // 主题类型不需要单独的内容框；其余都说明了用途。
  assert.equal(INPUT_KINDS.find((kind) => kind.value === "topic")?.isTopic, true);
  assert.ok(INPUT_KINDS.filter((kind) => !kind.isTopic).every((kind) => kind.hint && kind.placeholder));
  // 论文 PDF 走后端解析端点，不是把文件读进文本框。
  assert.equal(INPUT_KINDS.find((kind) => kind.value === "paper")?.isPaper, true);
});

test("改过的字段以用户为准，来源记为「你填写」", () => {
  const brief = emptyBrief();
  const changed = setBriefField({ ...brief, topic: "动量法" }, inferred, "topic", "动量法");
  assert.equal(changed.origins.topic, "explicit");
  assert.equal(changed.origins.audience, "inferred");
  assert.equal(setBriefField(brief, inferred, "focus_points", ["重点"])["origins"].focus_points, "explicit");
});

test("创作要求的每个字段都有中文名", () => {
  assert.deepEqual(Object.keys(BRIEF_FIELD_LABELS).sort(), (Object.keys(inferred) as BriefField[]).sort());
});

test("提交前整理：去掉空项与空白，时长落在合理范围，不认识的取值回退", () => {
  const clean = sanitizeBrief({
    topic: "  GAE ",
    audience: " ",
    target_duration: 5,
    focus_points: [" 数学推导 ", "", "计算过程"],
    tone: "随口一说" as Brief["tone"],
    aspect_ratio: "4:3",
  });
  assert.deepEqual(clean, {
    topic: "GAE",
    audience: "",
    target_duration: 10,
    focus_points: ["数学推导", "计算过程"],
    tone: "技术科普",
    aspect_ratio: "9:16",
  });
  assert.equal(clampDuration(59.6), 60);
  assert.equal(clampDuration(5000), 600);
  assert.equal(clampDuration(Number.NaN), 60);
});

test("提取时只把「显式且非空」的字段交给后端当作用户的意思", () => {
  const brief = { ...emptyBrief(), topic: "动量法", audience: "  ", focus_points: [] };
  const some: Origins = { ...inferred, audience: "explicit", target_duration: "explicit" };
  // 显式但为空的受众不算；显式的时长（60）算；推断的主题不算。
  assert.deepEqual(explicitFields(brief, some), { target_duration: 60 });
  assert.deepEqual(explicitFields(brief, { ...some, topic: "explicit" }), { topic: "动量法", target_duration: 60 });
  assert.deepEqual(explicitFields(emptyBrief(), inferred), {});
});

test("提取结果不覆盖用户已经填好的字段", () => {
  const typed = setBriefField(emptyBrief(), inferred, "audience", "算法工程师");
  const { brief, origins } = mergeExtraction(
    typed.brief,
    typed.origins,
    { ...emptyBrief(), topic: "GAE", audience: "通用技术受众", target_duration: 90, focus_points: ["数学推导"] },
    inferred,
  );
  assert.equal(brief.audience, "算法工程师");
  assert.equal(origins.audience, "explicit");
  assert.equal(brief.topic, "GAE");
  assert.equal(brief.target_duration, 90);
  assert.equal(origins.topic, "inferred");
});

test("策划弹窗里的创作要求：老项目按缺省值补齐，空项与首尾空白不算改动", () => {
  const legacy = briefDraftOf({ brief: null, origins: null, audience: "学生" });
  assert.equal(legacy.tone, "技术科普");
  assert.deepEqual(legacy.focus_points, []);
  // 老项目的主题与受众是用户建项目时给的，记为显式；其余是系统缺省的。
  assert.deepEqual(legacy.origins, { ...inferred, topic: "explicit", audience: "explicit" });
  const current = briefDraftOf({
    brief: { ...emptyBrief(), tone: "深度解析", focus_points: ["推导", "计算"] },
    origins: inferred,
    audience: null,
  });
  assert.deepEqual(current, { tone: "深度解析", focus_points: ["推导", "计算"], origins: inferred });
  assert.equal(briefDiffers(current, { ...current, focus_points: ["推导", " 计算 ", ""] }), false);
  assert.equal(briefDiffers(current, { ...current, tone: "实操教程" }), true);
  assert.equal(briefDiffers(current, { ...current, origins: { ...inferred, tone: "explicit" } }), true);
});

test("主题类型下主题框里写的就是输入本身：提取时不把它当成用户定下的主题", () => {
  const typed = { ...emptyBrief(), topic: "从零开始讲解 GAE，做一条 90 秒的抖音科普视频" };
  const origins: Origins = { ...inferred, topic: "explicit" };
  assert.deepEqual(extractionInput(typed, origins, "topic").explicit, {});
  // 别的类型里主题照常算用户填的。
  assert.deepEqual(extractionInput(typed, origins, "text").explicit, { topic: typed.topic });
});

test("输出比例就是渲染支持的画幅：竖屏与横屏可选，不认识的取值回退竖屏", () => {
  assert.deepEqual(
    SUPPORTED_RATIOS.map((ratio) => ratio.value),
    ["9:16", "16:9"],
  );
  // 平台预设（PRD §5.8.1）：抖音 / 视频号 / 小红书 是竖屏，Bilibili 是横屏。
  assert.match(SUPPORTED_RATIOS[0].platforms, /抖音/);
  assert.match(SUPPORTED_RATIOS[0].platforms, /小红书/);
  assert.match(SUPPORTED_RATIOS[1].platforms, /哔哩哔哩/);
  assert.equal(SUPPORTED_RATIOS[0].size, "1080 × 1920");
  assert.equal(SUPPORTED_RATIOS[1].size, "1920 × 1080");
  assert.equal(sanitizeBrief({ ...emptyBrief(), aspect_ratio: "16:9" }).aspect_ratio, "16:9");
  assert.equal(sanitizeBrief({ ...emptyBrief(), aspect_ratio: "1:1" }).aspect_ratio, "9:16");
});

test("新建项目预填工作区设置里的默认比例与时长，并记为「你填写」", () => {
  const prefilled = initialBrief({ aspectRatio: "16:9", targetDuration: "90" });
  assert.equal(prefilled.brief.aspect_ratio, "16:9");
  assert.equal(prefilled.brief.target_duration, 90);
  // 是用户在工作区选的：AI 提取不会把它们改成模型的缺省值。
  assert.deepEqual(prefilled.origins, { ...inferred, aspect_ratio: "explicit", target_duration: "explicit" });
  // 没给、不支持或不合法的设置不预填：仍是推断的缺省值。
  assert.deepEqual(initialBrief({}), { brief: emptyBrief(), origins: inferred });
  assert.deepEqual(initialBrief({ aspectRatio: "1:1", targetDuration: "abc" }), {
    brief: emptyBrief(),
    origins: inferred,
  });
  assert.deepEqual(initialBrief(null), { brief: emptyBrief(), origins: inferred });
  // 模板带的主题记为用户填写；超出范围的时长钳回合理范围。
  const templated = initialBrief({}, "梯度下降");
  assert.equal(templated.brief.topic, "梯度下降");
  assert.equal(templated.origins.topic, "explicit");
  assert.equal(initialBrief({ targetDuration: "999" }).brief.target_duration, MAX_TARGET_DURATION);
});
