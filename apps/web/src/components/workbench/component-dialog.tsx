"use client";

import { useState } from "react";
import { api, describeError } from "@/lib/api";
import { Alert, Button, Field, Textarea } from "../ui";
import { Modal } from "../modal";

/**
 * 自然语言自定义组件（PRD 第四阶段）：描述需求 → LLM 生成登记代码 → 应用到工作区
 * → 契约检查。生成的组件在工作区（未提交的 git 变更），人工评审通过后随仓库提交；
 * 重启开发服务后预览即可使用新组件。
 */
export function ComponentDialog({
  close,
  onSaved,
  onSaveError,
}: {
  close: () => void;
  onSaved: (message: string) => void;
  onSaveError: (message: string) => void;
}) {
  const [instruction, setInstruction] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ key: string; steps: string[]; audit_pass: boolean; audit?: string; attempts: number } | null>(null);

  const generate = async () => {
    if (instruction.trim().length < 4) {
      onSaveError("先描述想要的组件（至少 4 个字）");
      return;
    }
    setBusy(true);
    try {
      const result = await api.generateComponent(instruction.trim());
      setResult(result);
      if (result.audit_pass) {
        onSaved(`组件 ${result.key} 已生成并通过契约检查（工作区未提交，评审后随仓库提交）`);
      }
    } catch (error) {
      onSaveError(describeError(error));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal title="AI 生成动画组件" close={close}>
      <div className="space-y-3 text-sm">
        <Field label="描述想要的组件" hint="例如「注意力权重条形图」「卷积核滑动的特征图对比」">
          <Textarea
            rows={3}
            value={instruction}
            placeholder="描述这个组件要表达什么算法概念、画面长什么样"
            onChange={(e) => setInstruction(e.target.value)}
          />
        </Field>
        <div className="flex items-center justify-end gap-2">
          <Button onClick={close}>关闭</Button>
          <Button variant="primary" loading={busy} onClick={() => void generate()}>
            生成组件
          </Button>
        </div>
        {result ? (
          result.audit_pass ? (
            <Alert tone="success">
              组件 <b>{result.key}</b> 已生成（{result.attempts} 次尝试）并通过契约检查：
              <ul className="mt-1 list-disc space-y-0.5 pl-4 text-xs">
                {result.steps.map((step, index) => (
                  <li key={index}>{step}</li>
                ))}
              </ul>
              <div className="mt-1 text-xs">
                代码在工作区（git 未提交）。重启开发服务后预览即可使用；评审 diff 后随仓库提交。
              </div>
            </Alert>
          ) : (
            <Alert tone="error">
              生成的组件未通过契约检查（{result.attempts} 次尝试）：
              <pre className="mt-1 max-h-40 overflow-auto whitespace-pre-wrap text-xs">{result.audit}</pre>
              <div className="mt-1 text-xs">生成代码留在工作区，可以修改后重试或 git checkout 还原。</div>
            </Alert>
          )
        ) : null}
      </div>
    </Modal>
  );
}
