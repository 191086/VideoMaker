import assert from "node:assert/strict";
import { test } from "node:test";
import { ApiError, assetUsagesOf, describeError, friendlyMessage, networkError, parseApiError, reviewIssuesOf } from "./api-error.ts";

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

test("friendlyMessage 把底层异常换成一句话说明，原文进 detail", () => {
  // LLM 上游断流：不再整段亮英文协议错误。
  const llm = friendlyMessage("LLM 调用失败：LLM 请求失败：RemoteProtocolError: peer closed connection without sending complete message body (incomplete chunked read)");
  assert.equal(llm.message, "AI 服务连接中断，请稍后重试。");
  assert.ok(llm.detail.includes("RemoteProtocolError"));
  // edge-tts 超时：横幅尾部不再悬着空冒号。
  const tts = friendlyMessage("配音失败：edge-tts 合成失败：TimeoutError:");
  assert.equal(tts.message, "配音服务暂时不可用（超时或网络中断），请稍后重试。");
  // 断网走 networkError 的「无法连接后端」。
  assert.equal(friendlyMessage(describeError(networkError("http://x", "Failed to fetch"))).message, "网络连接失败，请检查网络或后端服务是否在运行。");
  // 限流按状态码判断：传 error 对象才认 429。
  const limited = parseApiError(429, "Too Many Requests", { detail: "上游限流" });
  assert.equal(friendlyMessage(limited).message, "AI 服务限流中，请稍等片刻再重试。");
  // 只靠状态码命中：detail 换成无文本特征的说明，状态路径单独可达。
  const limitedByStatus = friendlyMessage(parseApiError(429, "Too Many Requests", { detail: "本窗口配额已用尽" }));
  assert.equal(limitedByStatus.message, "AI 服务限流中，请稍等片刻再重试。");
  assert.equal(limitedByStatus.detail, "本窗口配额已用尽");
  // 同样的文本不是 429 就不误判。
  assert.equal(friendlyMessage(parseApiError(400, "Bad Request", { detail: "本窗口配额已用尽" })).message, "本窗口配额已用尽");
  // 5xx 状态行（后端没给 detail 时的 "500 Internal Server Error"）也换成人话。
  const serverError = friendlyMessage(parseApiError(500, "Internal Server Error", undefined));
  assert.equal(serverError.message, "后端服务暂时不可用，请稍后重试。");
  assert.equal(serverError.detail, "500 Internal Server Error");
  // 带底层细节的 502 同样按状态命中，原文进 detail。
  const badGateway = friendlyMessage(parseApiError(502, "Bad Gateway", { detail: "upstream reset" }));
  assert.equal(badGateway.message, "后端服务暂时不可用，请稍后重试。");
  // 5xx 只做兜底：文本特征命中时给具体文案，不被通用「服务暂时不可用」吞掉。
  const ttsDown = friendlyMessage(parseApiError(502, "Bad Gateway", { detail: "配音失败：edge-tts 合成失败：TimeoutError:" }));
  assert.equal(ttsDown.message, "配音服务暂时不可用（超时或网络中断），请稍后重试。");
  const llmDown = friendlyMessage(
    parseApiError(502, "Bad Gateway", { detail: "LLM 调用失败：LLM 请求失败：RemoteProtocolError: peer closed connection" }),
  );
  assert.equal(llmDown.message, "AI 服务连接中断，请稍后重试。");
  // 4xx 业务错误不走状态替换。
  assert.equal(friendlyMessage(parseApiError(404, "Not Found", { detail: "项目不存在" })).message, "项目不存在");
  // 长任务契约（设计 §5.3）的 409 冲突码按 detail.code 命中；detail 里带 message 时原文进 detail。
  const jobRunning = friendlyMessage(parseApiError(409, "Conflict", { detail: { code: "job_already_running", job_id: "j1", kind: "tts" } }));
  assert.equal(jobRunning.message, "已有任务进行中，可取消后再试。");
  const jobRunningWithMessage = friendlyMessage(
    parseApiError(409, "Conflict", { detail: { code: "job_already_running", message: "配音进行中", job_id: "j1" } }),
  );
  // 后端给了贴合场景的 message 时优先展示（如按 kind 换词、删除项目场景），映射只做兜底。
  assert.equal(jobRunningWithMessage.message, "配音进行中");
  assert.equal(jobRunningWithMessage.detail, "配音进行中");
  const projectRunning = friendlyMessage(
    parseApiError(409, "Conflict", { detail: { code: "project_job_running", job_id: "j1", kind: "storyboard" } }),
  );
  assert.equal(projectRunning.message, "任务进行中，暂不能修改分镜。");
  // 其它 409 冲突不受影响。
  const other409 = friendlyMessage(parseApiError(409, "Conflict", { detail: { message: "仍被引用", shots: [] } }));
  assert.equal(other409.message, "仍被引用");
  // 任务级 internal_error（文本特征）：给可续跑的中性说明，原文进 detail。
  const internal = friendlyMessage("任务中止：internal_error: runner crashed");
  assert.equal(internal.message, "系统内部异常导致任务中止，已完成的镜头已保留，请重新发起。");
  assert.ok(internal.detail.includes("internal_error"));
  // 业务文本里恰好含数字 429：不是状态码来源，不误判。
  const looksLike429 = friendlyMessage("删除失败：素材仍被 429 个分镜引用");
  assert.equal(looksLike429.message, "删除失败：素材仍被 429 个分镜引用");
  assert.equal(looksLike429.detail, "");
  // 业务错误（无可识别特征）原样返回，detail 为空。
  const plain = friendlyMessage("请先选择一个分镜");
  assert.equal(plain.message, "请先选择一个分镜");
  assert.equal(plain.detail, "");
});
