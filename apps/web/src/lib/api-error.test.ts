import assert from "node:assert/strict";
import { test } from "node:test";
import { ApiError, assetUsagesOf, describeError, networkError, parseApiError, reviewIssuesOf } from "./api-error.ts";

test("字符串 detail 直接作为错误说明", () => {
  const error = parseApiError(400, "Bad Request", { detail: "不支持的素材格式" });
  assert.ok(error instanceof ApiError);
  assert.equal(error.status, 400);
  assert.equal(error.message, "不支持的素材格式");
  assert.deepEqual(error.issues, []);
  assert.deepEqual(error.data, {});
});

test("对象 detail 取 message 与 issues，其余字段放进 data", () => {
  const issues = [{ path: "elements[0].props.src", message: "缺少来源" }];
  const error = parseApiError(422, "Unprocessable Entity", { detail: { message: "Scene DSL 校验失败", issues } });
  assert.equal(error.message, "Scene DSL 校验失败");
  assert.deepEqual(error.issues, issues);

  const blocked = parseApiError(409, "Conflict", {
    detail: { message: "素材仍被 2 个分镜引用", shots: [{ id: "s1", title: "过程演示", order: 2 }] },
  });
  assert.deepEqual(blocked.data, { shots: [{ id: "s1", title: "过程演示", order: 2 }] });
});

test("没有可读 detail 时退回状态行；非 JSON 响应体也不会抛出", () => {
  assert.equal(parseApiError(500, "Internal Server Error", undefined).message, "500 Internal Server Error");
  assert.equal(parseApiError(502, "Bad Gateway", "<html>oops</html>").message, "502 Bad Gateway");
  assert.equal(parseApiError(404, "Not Found", { detail: null }).message, "404 Not Found");
});

test("素材删除被拒时取出仍在引用它的分镜，其它情况返回 null", () => {
  const usages = [{ id: "s1", title: "过程演示", order: 0 }];
  const blocked = parseApiError(409, "Conflict", { detail: { message: "仍被引用", shots: usages } });
  assert.deepEqual(assetUsagesOf(blocked), usages);
  // 409 但没有 shots 字段、其它状态码、非 ApiError：都不是「素材被引用」。
  assert.deepEqual(assetUsagesOf(parseApiError(409, "Conflict", { detail: "其它冲突" })), []);
  assert.equal(assetUsagesOf(parseApiError(404, "Not Found", { detail: "素材不存在" })), null);
  assert.equal(assetUsagesOf(new Error("boom")), null);
  assert.equal(assetUsagesOf(null), null);
});

test("技术内容审核被拒（409）时取出分级问题清单，其它情况返回 null", () => {
  const issues = [
    { level: "error", code: "unsupported_claim", message: "无依据的性能结论", shotIndex: 1, quote: "100%", suggestion: "改为量级描述" },
    { level: "suggestion", code: "hook", message: "钩子提前", shotIndex: 0, quote: null, suggestion: null },
  ];
  const blocked = parseApiError(409, "Conflict", { detail: { message: "审核发现 1 个错误", issues } });
  assert.deepEqual(reviewIssuesOf(blocked), issues);
  // 素材删除的 409 没有 issues 字段：不是审核结果。
  assert.equal(reviewIssuesOf(parseApiError(409, "Conflict", { detail: { message: "仍被引用", shots: [] } })), null);
  assert.equal(reviewIssuesOf(parseApiError(400, "Bad Request", { detail: "参数错误" })), null);
  assert.equal(reviewIssuesOf(new Error("boom")), null);
});

test("网络错误与 describeError", () => {
  const offline = networkError("http://localhost:8000", "Failed to fetch");
  assert.equal(offline.status, 0);
  assert.equal(offline.message, "无法连接后端 http://localhost:8000：Failed to fetch");
  assert.equal(describeError(offline), offline.message);
  assert.equal(describeError(new Error("boom")), "boom");
  assert.equal(describeError("plain"), "plain");
  // 校验问题逐条列在说明后面：用户要知道是哪个字段不合法。
  assert.equal(
    describeError(new ApiError(422, "场景校验失败", [{ path: "elements[0].x", message: "超出画布" }])),
    "场景校验失败\nelements[0].x: 超出画布",
  );
});
