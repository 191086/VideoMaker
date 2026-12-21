"use client";

import type { ReviewIssue } from "@/lib/api";
import { Alert, Button } from "../ui";
import { Modal } from "../modal";

/**
 * 技术内容审核结果（PRD §5.2.5）：error（生成分镜前必须修复或确认忽略）/
 * warning（重点复核）/ suggestion（表达优化）三级分开呈现。
 * 「忽略错误并继续生成」是用户的显式确认——后端靠这个确认放行被阻塞的生成。
 */
export function ReviewDialog({
  issues,
  shotTitles,
  busy,
  close,
  onConfirm,
}: {
  issues: ReviewIssue[];
  shotTitles: string[];
  busy: boolean;
  close: () => void;
  onConfirm: () => void;
}) {
  const errors = issues.filter((issue) => issue.level === "error");
  const warnings = issues.filter((issue) => issue.level === "warning");
  const suggestions = issues.filter((issue) => issue.level === "suggestion");

  const item = (issue: ReviewIssue, index: number) => (
    <li key={index}>
      {issue.shotIndex != null && shotTitles[issue.shotIndex] ? (
        <span className="font-medium">「{shotTitles[issue.shotIndex]}」：</span>
      ) : null}
      {issue.message}
      {issue.quote ? <span className="text-muted">（原文：{issue.quote}）</span> : null}
      {issue.suggestion ? <div className="mt-0.5 text-muted">建议：{issue.suggestion}</div> : null}
    </li>
  );

  return (
    <Modal title="技术内容审核" close={close}>
      <div className="space-y-3 text-sm">
        {issues.length === 0 ? (
          <Alert tone="success">
            审核通过：没有发现算法概念、公式变量、执行顺序、误导表达或无依据性能结论方面的问题。
          </Alert>
        ) : (
          <>
            {errors.length > 0 ? (
              <Alert>
                {errors.length} 个技术错误，不修复会导致视频讲错，建议先修改脚本：
                <ul className="mt-1 list-disc space-y-1 pl-4">{errors.map(item)}</ul>
              </Alert>
            ) : null}
            {warnings.length > 0 ? (
              <Alert tone="warning">
                {warnings.length} 个表达可能不准确或易误导，建议重点复核：
                <ul className="mt-1 list-disc space-y-1 pl-4">{warnings.map(item)}</ul>
              </Alert>
            ) : null}
            {suggestions.length > 0 ? (
              <Alert tone="info">
                {suggestions.length} 条表达优化建议，供参考：
                <ul className="mt-1 list-disc space-y-1 pl-4">{suggestions.map(item)}</ul>
              </Alert>
            ) : null}
          </>
        )}
        <div className="flex items-center justify-end gap-2">
          <Button onClick={close}>返回修改</Button>
          <Button variant="primary" loading={busy} onClick={onConfirm} disabled={issues.length === 0}>
            {errors.length > 0 ? "忽略错误并继续生成" : "继续生成"}
          </Button>
        </div>
      </div>
    </Modal>
  );
}
