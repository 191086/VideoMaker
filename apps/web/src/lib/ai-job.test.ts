import assert from "node:assert/strict";
import { test } from "node:test";
import {
  AI_JOB_CANCEL_LABELS,
  AI_JOB_RUNNING_LABELS,
  CONNECTION_LOST_NOTICE,
  POLL_BACKOFF_THRESHOLD,
  aiJobRowStepLabel,
  aiJobStepLabel,
  formatElapsed,
  isJobActive,
  pollIntervalMs,
  refineBestScore,
  refineKeptNotice,
  refineOutcome,
  refineOutcomeBanner,
  refinePhaseLabel,
  refineStepPhase,
  remainingStoryboardCount,
  storyboardOutcome,
  storyboardTerminalNotice,
  ttsOutcome,
  ttsPhaseLabel,
  ttsTerminalNotice,
  type AiJob,
  type AiJobShotDetail,
  type AiJobStepDetail,
  type RefineResultData,
} from "./ai-job.ts";
import { ttsResumeNotice } from "./job-labels.ts";

function job(overrides: Partial<AiJob> = {}): AiJob {
  return {
    id: "job-1",
    project_id: "p1",
    kind: "storyboard",
    status: "running",
    progress: 0.5,
    done: 3,
    total: 6,
    phase: "shots",
    current_step: "生成分镜 4/6：公式",
    shots: [],
    steps: [],
    target_shot_id: null,
    result: null,
    cancel_requested: false,
    error_code: null,
    error: null,
    elapsed_seconds: 30,
    created_at: "2026-12-26T00:00:00Z",
    started_at: "2026-12-26T00:00:01Z",
    finished_at: null,
    ...overrides,
  };
}

const shot = (status: AiJobShotDetail["status"]): AiJobShotDetail => ({ shot_id: `s-${status}`, title: "t", status });

test("isJobActive 只认 pending / running，不看 kind", () => {
  for (const status of ["pending", "running"] as const) assert.equal(isJobActive(job({ status })), true);
  for (const status of ["succeeded", "failed", "cancelled"] as const) assert.equal(isJobActive(job({ status })), false);
  assert.equal(isJobActive(null), false);
  assert.equal(isJobActive(undefined), false);
});

test("轮询间隔：连续失败 3 次起改 10 秒退避，成功复位由调用方计数", () => {
  assert.equal(pollIntervalMs(0), 2000);
  assert.equal(pollIntervalMs(1), 2000);
  assert.equal(pollIntervalMs(2), 2000);
  assert.equal(pollIntervalMs(POLL_BACKOFF_THRESHOLD), 10000);
  assert.equal(pollIntervalMs(10), 10000);
});

test("formatElapsed：不足一小时 mm:ss，超过后 h:mm:ss", () => {
  assert.equal(formatElapsed(0), "00:00");
  assert.equal(formatElapsed(5), "00:05");
  assert.equal(formatElapsed(754), "12:34");
  assert.equal(formatElapsed(3723), "1:02:03");
});

test("aiJobStepLabel：有 current_step 原样展示，排队 / 审核阶段给默认文案", () => {
  assert.equal(aiJobStepLabel(job()), "生成分镜 4/6：公式");
  assert.equal(aiJobStepLabel(job({ status: "pending", current_step: null })), "排队中…");
  assert.equal(aiJobStepLabel(job({ current_step: null, phase: "review" })), "正在内容审核…");
  assert.equal(aiJobStepLabel(job({ current_step: null })), "正在准备…");
});

test("storyboardOutcome 六分支", () => {
  // 全部 ok
  assert.deepEqual(storyboardOutcome(job({ status: "succeeded", shots: [shot("ok"), shot("ok")] })), { kind: "all_ok" });
  // 部分 k 镜未通过
  assert.deepEqual(
    storyboardOutcome(job({ status: "succeeded", done: 6, shots: [shot("ok"), shot("ok"), shot("ok"), shot("ok"), shot("error"), shot("error")] })),
    { kind: "partial", done: 4, failed: 2 },
  );
  // review_blocked：问题清单从 result.issues 取
  const issues = [{ level: "error", code: "x", message: "m", shotIndex: 0, quote: null, suggestion: null }];
  assert.deepEqual(storyboardOutcome(job({ status: "failed", error_code: "review_blocked", result: { issues } })), {
    kind: "review_blocked",
    issues,
  });
  // llm_error / cancelled / interrupted 的「已完成 k 镜」按 shots 明细统计（done 是进度单元，含审核步）。
  assert.deepEqual(
    storyboardOutcome(job({ status: "failed", error_code: "llm_error", error: "上游断流", done: 3, shots: [shot("ok"), shot("ok"), shot("error")] })),
    { kind: "llm_error", message: "上游断流", done: 2 },
  );
  assert.deepEqual(storyboardOutcome(job({ status: "cancelled", done: 4, shots: [shot("ok"), shot("ok"), shot("ok"), shot("cancelled")] })), {
    kind: "cancelled",
    done: 3,
  });
  assert.deepEqual(storyboardOutcome(job({ status: "failed", error_code: "interrupted", done: 5, shots: [shot("ok"), shot("ok"), shot("ok"), shot("pending")] })), {
    kind: "interrupted",
    done: 3,
  });
  // internal_error（可续跑的任务级失败）
  assert.deepEqual(storyboardOutcome(job({ status: "failed", error_code: "internal_error", done: 4, shots: [shot("ok"), shot("ok"), shot("cancelled")] })), {
    kind: "internal_error",
    done: 2,
  });
  // 进行中返回 null
  assert.equal(storyboardOutcome(job({ status: "running" })), null);
  assert.equal(storyboardOutcome(job({ status: "pending" })), null);
});

test("storyboardTerminalNotice：各终态文案，review_blocked 不走提示", () => {
  const text = (outcome: ReturnType<typeof storyboardOutcome>) => outcome && storyboardTerminalNotice(outcome)?.text;
  assert.equal(text(storyboardOutcome(job({ status: "succeeded", shots: [shot("ok")] }))), "分镜生成完成");
  assert.equal(
    text(storyboardOutcome(job({ status: "succeeded", shots: [shot("ok"), shot("error"), shot("error")] }))),
    "1 镜完成，2 镜未通过校验，可在检查器里重新生成",
  );
  assert.equal(text(storyboardOutcome(job({ status: "cancelled", shots: [shot("ok"), shot("ok"), shot("cancelled")] }))), "已取消，已完成的 2 镜已保存");
  assert.equal(
    text(storyboardOutcome(job({ status: "failed", error_code: "llm_error", error: "上游断流", shots: [shot("ok"), shot("error")] }))),
    "生成中断：上游断流。已完成的 1 镜已保存",
  );
  assert.equal(
    text(storyboardOutcome(job({ status: "failed", error_code: "interrupted", shots: [shot("ok"), shot("ok"), shot("ok"), shot("pending")] }))),
    "服务重启导致生成中断，已完成的 3 镜已保存",
  );
  assert.equal(
    text(storyboardOutcome(job({ status: "failed", error_code: "internal_error", shots: [shot("ok"), shot("cancelled")] }))),
    "系统内部异常导致任务中止，已完成的镜头已保留，请重新发起",
  );
  assert.equal(storyboardTerminalNotice({ kind: "review_blocked", issues: [] }), null);
  // tone：全部成功 success，其余 warning
  assert.equal(storyboardTerminalNotice({ kind: "all_ok" })?.tone, "success");
  assert.equal(storyboardTerminalNotice({ kind: "partial", done: 4, failed: 2 })?.tone, "warning");
});

test("remainingStoryboardCount 与后端同口径：dsl_status 不是 ok 或没有场景", () => {
  const shots = [
    { dsl_status: "ok", scene: { elements: [] } },
    { dsl_status: "ok", scene: null }, // 异常组合也按待生成算
    { dsl_status: "error", scene: { elements: [] } },
    { dsl_status: "none", scene: null },
  ];
  assert.equal(remainingStoryboardCount(shots), 3);
});

test("Badge 与取消按钮的文案按 kind 区分（任务行三 kind 通用）", () => {
  assert.equal(AI_JOB_RUNNING_LABELS.storyboard, "生成中");
  assert.equal(AI_JOB_RUNNING_LABELS.ai_refine, "优化中");
  assert.equal(AI_JOB_RUNNING_LABELS.tts, "配音中");
  assert.equal(AI_JOB_CANCEL_LABELS.storyboard, "取消生成");
  assert.equal(AI_JOB_CANCEL_LABELS.tts, "取消配音");
  assert.ok(CONNECTION_LOST_NOTICE.includes("后台运行"));
});

// ---------------------------------------------------------------------------
// ai_refine（前端二）：步骤文案、终态四分支与提示
// ---------------------------------------------------------------------------

const step = (status: AiJobStepDetail["status"], extra: Partial<AiJobStepDetail> = {}): AiJobStepDetail => ({ status, ...extra });

/** R=2 的标准 5 步：初始评审 + 2×（修改、复评）。runningIndex 之后的步骤 pending；传 99 表示全部已开始（空档场景）。 */
function refineSteps(runningIndex: number, extras: Record<number, Partial<AiJobStepDetail>> = {}): AiJobStepDetail[] {
  return [0, 1, 2, 3, 4].map((i) => {
    const status = i < runningIndex ? "ok" : i === runningIndex ? "running" : "pending";
    return step(status as AiJobStepDetail["status"], extras[i] ?? {});
  });
}

function refineJobOverrides(steps: AiJobStepDetail[], overrides: Partial<AiJob> = {}): Partial<AiJob> {
  return { kind: "ai_refine", target_shot_id: "shot-1", steps, ...overrides };
}

/** 已采纳的一轮（复评 76 分，严格提分）。 */
const adoptedRound = { index: 1, score_before: 72, issues: [], applied: true, note: "已采纳" };

/** 已完成的 ai_refine 结果（RefineOut 同构，72 → 80）。 */
function refineResult(overrides: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    changed: true,
    initial_score: 72,
    final_score: 80,
    verdict: "构图更清晰",
    rounds: [{ ...adoptedRound }, { index: 2, score_before: 76, issues: [], applied: true, note: "已采纳" }],
    remaining_issues: [],
    shot: { id: "shot-1", scene_version: 7 },
    ...overrides,
  };
}

/** 只采纳了第 1 轮的部分结果（72 → 76）。 */
const partialResult = refineResult({ final_score: 76, rounds: [{ ...adoptedRound }] }) as unknown as RefineResultData;

test("refineStepPhase：2R+1 步的固定次序（0 初始评审，奇数修改，偶数复评）", () => {
  assert.deepEqual(refineStepPhase(0), { round: 0, kind: "initial" });
  assert.deepEqual(refineStepPhase(1), { round: 1, kind: "modify" });
  assert.deepEqual(refineStepPhase(2), { round: 1, kind: "review" });
  assert.deepEqual(refineStepPhase(3), { round: 2, kind: "modify" });
  assert.deepEqual(refineStepPhase(4), { round: 2, kind: "review" });
});

test("refineBestScore 取评审步的最高分，忽略修改步的 attempts", () => {
  assert.equal(refineBestScore([]), null);
  assert.equal(refineBestScore([step("ok", { score: 72 }), step("ok"), step("ok", { score: 80 })]), 80);
  // 分数不保证单调（未采纳的复评可能更低）：取最大值
  assert.equal(refineBestScore([step("ok", { score: 80 }), step("ok"), step("ok", { score: 76 })]), 80);
});

test("refinePhaseLabel：复评带当前最高分，修改步带校验重试，初始评审无分", () => {
  // 设计示例：第 1 轮复评 · 当前最高 80 分
  assert.equal(
    refinePhaseLabel({ status: "running", current_step: null, steps: refineSteps(2, { 0: { score: 72 } }) }),
    "第 1 轮复评 · 当前最高 72 分",
  );
  assert.equal(
    refinePhaseLabel({ status: "running", current_step: null, steps: refineSteps(4, { 0: { score: 72 }, 2: { score: 80 } }) }),
    "第 2 轮复评 · 当前最高 80 分",
  );
  // 修改步带校验重试（分母为后端缺省的 3）
  assert.equal(
    refinePhaseLabel({ status: "running", current_step: null, steps: refineSteps(1, { 0: { score: 72 }, 1: { attempts: 2 } }) }),
    "第 1 轮修改（第 2/3 次校验重试） · 当前最高 72 分",
  );
  // 初始评审还没有分数
  assert.equal(refinePhaseLabel({ status: "running", current_step: null, steps: refineSteps(0) }), "初始评审");
  // steps 未写出：退回 current_step（去前缀）或通用文案
  assert.equal(
    refinePhaseLabel({ status: "running", current_step: "AI 优化：第 1 轮修改（第 2/3 次校验重试）", steps: [] }),
    "第 1 轮修改（第 2/3 次校验重试）",
  );
  assert.equal(refinePhaseLabel({ status: "pending", current_step: null, steps: [] }), "排队中…");
  assert.equal(refinePhaseLabel({ status: "running", current_step: null, steps: [] }), "正在准备…");
  // 两步之间的空档（没有 running 步）：落到最近一条完成（ok）的步骤
  const gapSteps = [0, 1, 2].map((i) => step("ok", i === 0 ? { score: 72 } : i === 2 ? { score: 76 } : {})).concat([step("pending"), step("pending")]);
  assert.equal(refinePhaseLabel({ status: "running", current_step: null, steps: gapSteps }), "第 1 轮复评 · 当前最高 76 分");
  // R=3（7 步）：第 3 轮修改进行中
  const seven = Array.from({ length: 7 }, (_, i) => (i < 5 ? step("ok", i % 2 === 1 ? {} : { score: [72, 76, 80][i / 2] ?? 80 }) : i === 5 ? step("running", { attempts: 1 }) : step("pending")));
  assert.equal(refinePhaseLabel({ status: "running", current_step: null, steps: seven }), "第 3 轮修改（第 1/3 次校验重试） · 当前最高 80 分");
  // skipped 不是「当前阶段」：空档回退只认 ok 步（第 3、4 步 skipped 时落在第 1 轮复评）
  const skippedTail = [step("ok", { score: 72 }), step("ok"), step("ok", { score: 76 }), step("skipped"), step("pending")];
  assert.equal(refinePhaseLabel({ status: "running", current_step: null, steps: skippedTail }), "第 1 轮复评 · 当前最高 76 分");
  // 只有 skipped / pending 时回退到初始评审（index 0 兜底）
  const onlySkipped = [step("skipped"), step("pending"), step("pending"), step("pending"), step("pending")];
  assert.equal(refinePhaseLabel({ status: "running", current_step: null, steps: onlySkipped }), "初始评审");
});

test("aiJobRowStepLabel：ai_refine 带标题前缀（设计示例），其余 kind 走通用文案", () => {
  const jobWith = (overrides: Partial<AiJob>): AiJob => job(refineJobOverrides(refineSteps(2, { 0: { score: 80 } }), overrides));
  assert.equal(aiJobRowStepLabel(jobWith({ current_step: null }), "核心原理"), "AI 优化「核心原理」：第 1 轮复评 · 当前最高 80 分");
  assert.equal(aiJobRowStepLabel(jobWith({ current_step: null, status: "pending", steps: [] }), null), "AI 优化「当前分镜」：排队中…");
  assert.equal(aiJobRowStepLabel(job({ current_step: "生成分镜 4/6：公式" }), "核心原理"), "生成分镜 4/6：公式");
});

test("refineOutcome：succeeded 按 changed 分两支", () => {
  const changed = refineOutcome(job(refineJobOverrides([], { status: "succeeded", result: refineResult() })));
  assert.equal(changed?.kind, "changed");
  const unchanged = refineOutcome(job(refineJobOverrides([], { status: "succeeded", result: refineResult({ changed: false, final_score: 72, rounds: [] }) })));
  assert.equal(unchanged?.kind, "unchanged");
});

test("refineOutcome：取消 / 失败且已有采纳轮 → partial_kept；无采纳轮 → cancelled / failed", () => {
  const partial = refineOutcome(job(refineJobOverrides([], { status: "cancelled", result: partialResult as unknown as Record<string, unknown> })));
  assert.equal(partial?.kind, "partial_kept");
  // hasAdoptedRound 的 rounds.applied 分支：changed=false 但有已采纳轮（后端补写场景）同样算 partial_kept
  const roundsOnly = refineOutcome(
    job(refineJobOverrides([], { status: "cancelled", result: refineResult({ changed: false, rounds: [{ ...adoptedRound }] }) })),
  );
  assert.equal(roundsOnly?.kind, "partial_kept");
  const failedPartial = refineOutcome(
    job(refineJobOverrides([], { status: "failed", error_code: "llm_error", error: "上游断流", result: partialResult as unknown as Record<string, unknown> })),
  );
  assert.deepEqual(failedPartial, { kind: "partial_kept", result: partialResult });
  const cancelled = refineOutcome(job(refineJobOverrides([], { status: "cancelled", result: null })));
  assert.deepEqual(cancelled, { kind: "cancelled" });
  const failed = refineOutcome(job(refineJobOverrides([], { status: "failed", error_code: "llm_error", error: "上游断流" })));
  assert.deepEqual(failed, { kind: "failed", message: "上游断流" });
});

test("refineOutcome：interrupted 优先（重启丢内存补不了），进行中返回 null，结果异常按 failed", () => {
  const interrupted = refineOutcome(job(refineJobOverrides([], { status: "failed", error_code: "interrupted", result: refineResult() })));
  assert.deepEqual(interrupted, { kind: "interrupted" });
  assert.equal(refineOutcome(job(refineJobOverrides([], { status: "running" }))), null);
  assert.equal(refineOutcome(job(refineJobOverrides([], { status: "pending" }))), null);
  const malformed = refineOutcome(job(refineJobOverrides([], { status: "succeeded", result: { foo: 1 } })));
  assert.equal(malformed?.kind, "failed");
});

test("refineKeptNotice 与 refineOutcomeBanner：四分支文案", () => {
  assert.equal(refineKeptNotice(partialResult), "已保留第 1 轮的优化：72 → 76 分");
  assert.equal(refineOutcomeBanner({ kind: "changed", result: partialResult }), null);
  assert.equal(refineOutcomeBanner({ kind: "unchanged", result: partialResult }), null);
  assert.deepEqual(refineOutcomeBanner({ kind: "partial_kept", result: partialResult }), {
    text: "已保留第 1 轮的优化：72 → 76 分",
    tone: "warning",
  });
  assert.deepEqual(refineOutcomeBanner({ kind: "cancelled" }), { text: "已取消，原场景未变", tone: "warning" });
  assert.deepEqual(refineOutcomeBanner({ kind: "failed", message: "上游断流" }), { text: "优化失败：上游断流", tone: "error" });
  assert.equal(refineOutcomeBanner({ kind: "interrupted" })?.text.includes("可重新发起"), true);
});

// ---------------------------------------------------------------------------
// tts（前端三）：步骤文案、终态分支与提示
// ---------------------------------------------------------------------------

const ttsShot = (status: AiJobShotDetail["status"], extra: Partial<AiJobShotDetail> = {}): AiJobShotDetail => ({
  shot_id: `tts-${Math.random().toString(36).slice(2, 7)}`,
  title: "分镜",
  status,
  ...extra,
});

function ttsJobOverrides(shots: AiJobShotDetail[], overrides: Partial<AiJob> = {}): Partial<AiJob> {
  return { kind: "tts", shots, ...overrides };
}

function ttsResult(overrides: Record<string, unknown> = {}): Record<string, unknown> {
  return { voiced: 3, total: 6, failed_shot: null, ...overrides };
}

test("ttsPhaseLabel：running 镜带步骤后缀，空档回退最近完成镜，无 shots 退通用文案", () => {
  // 设计示例「配音 3/8：标题（补留白）」
  const running = [ttsShot("ok"), ttsShot("ok"), ttsShot("running", { title: "产品亮相", step: "补留白" }), ttsShot("pending")];
  assert.equal(ttsPhaseLabel({ status: "running", current_step: null, shots: running }), "配音 3/4：产品亮相（补留白）");
  // 合成中（无后缀）
  assert.equal(
    ttsPhaseLabel({ status: "running", current_step: null, shots: [ttsShot("running", { title: "核心", step: "合成" })] }),
    "配音 1/1：核心（合成）",
  );
  // 空档：running 缺位落到最近 ok；skipped 不算当前镜
  const gap = [ttsShot("ok", { title: "甲" }), ttsShot("skipped"), ttsShot("pending")];
  assert.equal(ttsPhaseLabel({ status: "running", current_step: null, shots: gap }), "配音 1/3：甲");
  // shots 未写出：退 current_step（去前缀）或通用文案
  assert.equal(ttsPhaseLabel({ status: "running", current_step: "配音：第 2 镜", shots: [] }), "第 2 镜");
  assert.equal(ttsPhaseLabel({ status: "pending", current_step: null, shots: [] }), "排队中…");
  assert.equal(ttsPhaseLabel({ status: "running", current_step: null, shots: [] }), "正在准备…");
});

test("aiJobRowStepLabel 的 tts 分支走配音文案", () => {
  const shots = [ttsShot("ok"), ttsShot("running", { title: "产品亮相", step: "探测" })];
  assert.equal(aiJobRowStepLabel(job(ttsJobOverrides(shots)), null), "配音 2/2：产品亮相（探测）");
  assert.equal(aiJobRowStepLabel(job({ kind: "tts", current_step: null, status: "pending", shots: [] }), null), "排队中…");
});

test("ttsOutcome：成功（有新配音）/ 无待配 / 取消 / 失败 / 中断 / 非终态 null", () => {
  assert.deepEqual(ttsOutcome(job(ttsJobOverrides([], { status: "succeeded", result: ttsResult() }))), { kind: "voiced", voiced: 3 });
  assert.deepEqual(ttsOutcome(job(ttsJobOverrides([], { status: "succeeded", result: ttsResult({ voiced: 0, total: 0 }) }))), { kind: "all_already" });
  // succeeded 但 total>0 且 voiced=0：防御性按失败处理
  assert.equal(ttsOutcome(job(ttsJobOverrides([], { status: "succeeded", result: ttsResult({ voiced: 0, total: 6 }) })))?.kind, "failed");
  // 部分成功：取消 / 失败 / 中断但 voiced>0 都算 partial
  assert.deepEqual(ttsOutcome(job(ttsJobOverrides([], { status: "cancelled", result: ttsResult({ voiced: 2 }) }))), { kind: "partial", voiced: 2 });
  assert.deepEqual(
    ttsOutcome(job(ttsJobOverrides([], { status: "failed", error_code: "tts_error", error: "第 3 镜配音失败：合成超时", result: ttsResult({ voiced: 2 }) }))),
    { kind: "partial", voiced: 2 },
  );
  assert.deepEqual(ttsOutcome(job(ttsJobOverrides([], { status: "failed", error_code: "interrupted", result: ttsResult({ voiced: 1 }) }))), { kind: "partial", voiced: 1 });
  // 无新配音：cancelled / failed / interrupted 各自成立；interrupted 优先于 partial 判定
  assert.deepEqual(ttsOutcome(job(ttsJobOverrides([], { status: "cancelled", result: null }))), { kind: "cancelled" });
  assert.deepEqual(ttsOutcome(job(ttsJobOverrides([], { status: "failed", error_code: "tts_error", error: "第 1 镜配音失败：合成超时" }))), {
    kind: "failed",
    message: "第 1 镜配音失败：合成超时",
  });
  assert.deepEqual(ttsOutcome(job(ttsJobOverrides([], { status: "failed", error_code: "interrupted" }))), { kind: "interrupted" });
  assert.equal(ttsOutcome(job(ttsJobOverrides([], { status: "running" }))), null);
});

test("ttsTerminalNotice：续跑提示、失败原因、全已配、完成提示", () => {
  assert.deepEqual(ttsTerminalNotice({ kind: "voiced", voiced: 3 }, 6, 6), { text: "配音完成，本次新配好 3 镜。", tone: "success" });
  assert.deepEqual(ttsTerminalNotice({ kind: "all_already" }, 6, 6), { text: "所有分镜都已有配音", tone: "success" });
  // 部分成功：复用 ttsResumeNotice（fresh=2, after=5, total=6）
  assert.deepEqual(ttsTerminalNotice({ kind: "partial", voiced: 2 }, 5, 6), {
    text: ttsResumeNotice(2, 5, 6),
    tone: "warning",
  });
  assert.equal(
    ttsTerminalNotice({ kind: "partial", voiced: 2 }, 5, 6)?.text,
    "配音中断：本次新配好 2 镜，当前共 5/6 镜有配音；可再点「AI 配音」续跑（已完成的走缓存）。",
  );
  // 失败且无新配音：只显示原因（含第几镜）
  assert.deepEqual(ttsTerminalNotice({ kind: "failed", message: "第 3 镜配音失败：合成超时" }, 0, 6), {
    text: "配音失败：第 3 镜配音失败：合成超时。当前共 0/6 镜有配音。",
    tone: "warning",
  });
  assert.deepEqual(ttsTerminalNotice({ kind: "cancelled" }, 4, 6), { text: "已取消，本次没有新配音。当前共 4/6 镜有配音。", tone: "warning" });
  assert.equal(ttsTerminalNotice({ kind: "interrupted" }, 2, 6)?.text.includes("续跑"), true);
});
