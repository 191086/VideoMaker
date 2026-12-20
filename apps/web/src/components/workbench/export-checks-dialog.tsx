"use client";

import type { ExportCheckIssue } from "@/lib/api";
import { Alert, Button } from "../ui";
import { Modal } from "../modal";

/**
 * 导出前检查结果（PRD §5.8.4）：error（导出一定出问题）与 warning（质量风险）分开展示；
 * 系统不强制阻塞导出——「仍要导出」让用户自行取舍。
 */
export function ExportChecksDialog({
  issues,
  errors,
  busy,
  close,
  onExport,
}: {
  issues: ExportCheckIssue[];
  errors: number;
  busy: boolean;
  close: () => void;
  onExport: () => void;
}) {
  const errorItems = issues.filter((issue) => issue.level === "error");
  const warnings = issues.filter((issue) => issue.level === "warning");
  return (
    <Modal title="导出前检查" close={close}>
      <div className="space-y-3 text-sm">
        {issues.length === 0 ? (
          <p className="text-muted">检查通过：没有发现空白场景、越界元素、文字溢出、公式异常、音频缺失或字幕问题。</p>
        ) : (
          <>
            {errorItems.length > 0 ? (
              <Alert>
                {errors} 个问题会导致导出失败或空片段，建议先修复：
                <ul className="mt-1 list-disc space-y-0.5 pl-4">
                  {errorItems.map((issue, index) => (
                    <li key={index}>
                      {issue.shotTitle ? `${issue.shotTitle}：` : ""}
                      {issue.message}
                    </li>
                  ))}
                </ul>
              </Alert>
            ) : null}
            {warnings.length > 0 ? (
              <div className="rounded-lg border border-warning/40 bg-warning-panel p-3 text-warning">
                <div className="font-medium">{warnings.length} 个质量风险，可自行取舍：</div>
                <ul className="mt-1 list-disc space-y-0.5 pl-4">
                  {warnings.map((issue, index) => (
                    <li key={index}>
                      {issue.shotTitle ? `${issue.shotTitle}：` : ""}
                      {issue.message}
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
          </>
        )}
        <div className="flex items-center justify-end gap-2">
          <Button onClick={close}>返回修改</Button>
          <Button variant="primary" loading={busy} onClick={onExport}>
            {issues.length > 0 ? "仍要导出" : "开始导出"}
          </Button>
        </div>
      </div>
    </Modal>
  );
}
