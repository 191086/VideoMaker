import assert from "node:assert/strict";
import { test } from "node:test";
import { renderStepLabel, ttsResumeNotice } from "./job-labels.ts";

test("renderStepLabel 把准备阶段显示为「准备分镜 n/m · 标题」", () => {
  assert.equal(renderStepLabel("渲染分镜 2/5:标注公式"), "准备分镜 2/5 · 标注公式");
  // 全角冒号同样识别；标题两侧空白去掉。
  assert.equal(renderStepLabel("渲染分镜 2/5：  标注公式 "), "准备分镜 2/5 · 标注公式");
  // 没有标题就不带分隔符。
  assert.equal(renderStepLabel("渲染分镜 3/5"), "准备分镜 3/5");
});

test("renderStepLabel 保持完成阶段的原样，数字不回退", () => {
  assert.equal(renderStepLabel("渲染分镜 5/5 完成"), "渲染分镜 5/5 完成");
  // 「1/3 完成」是渲染阶段自己的进度，不会被当成准备阶段。
  assert.equal(renderStepLabel("渲染分镜 1/3 完成"), "渲染分镜 1/3 完成");
});

test("renderStepLabel 对空值与其它文案原样返回", () => {
  assert.equal(renderStepLabel(null), "");
  assert.equal(renderStepLabel(""), "");
  assert.equal(renderStepLabel("拼接视频"), "拼接视频");
  assert.equal(renderStepLabel("混音"), "混音");
});

test("ttsResumeNotice 区分部分成功与全部失败", () => {
  // fresh > 0（部分成功）：给出续跑指引。
  assert.equal(
    ttsResumeNotice(2, 4, 6),
    "配音中断：本次新配好 2 镜，当前共 4/6 镜有配音；可再点「AI 配音」续跑（已完成的走缓存）。",
  );
  // fresh = 0：没有新配音，不提示续跑。
  assert.equal(ttsResumeNotice(0, 0, 3), "配音失败，本次没有新配音。当前共 0/3 镜有配音。");
});
