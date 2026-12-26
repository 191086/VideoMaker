import assert from "node:assert/strict";
import { test } from "node:test";
import {
  AI_JOB_CANCEL_LABELS,
  AI_JOB_RUNNING_LABELS,
  CONNECTION_LOST_NOTICE,
  POLL_BACKOFF_THRESHOLD,
  aiJobStepLabel,
  formatElapsed,
  isJobActive,
  pollIntervalMs,
  remainingStoryboardCount,
  storyboardOutcome,
  storyboardTerminalNotice,
  type AiJob,
  type AiJobShotDetail,
} from "./ai-job.ts";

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

test("Badge 与取消按钮的文案按 kind 区分（结构泛化，本 PR 只用 storyboard）", () => {
  assert.equal(AI_JOB_RUNNING_LABELS.storyboard, "生成中");
  assert.equal(AI_JOB_RUNNING_LABELS.ai_refine, "优化中");
  assert.equal(AI_JOB_RUNNING_LABELS.tts, "配音中");
  assert.equal(AI_JOB_CANCEL_LABELS.storyboard, "取消生成");
  assert.equal(AI_JOB_CANCEL_LABELS.tts, "取消配音");
  assert.ok(CONNECTION_LOST_NOTICE.includes("后台运行"));
});
