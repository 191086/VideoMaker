"use client";

import { useState } from "react";
import { api, describeError } from "@/lib/api";
import type { ComponentPackage } from "@/lib/types";
import { Alert, Button, Field, Textarea } from "../ui";
import { Modal } from "../modal";

type GenerateResult = {
  key: string;
  label: string;
  audit_pass: boolean;
  audit?: string;
  checks?: Record<string, boolean>;
  package?: ComponentPackage;
  attempts: number;
};

/**
 * 自然语言自定义组件（PRD 第四阶段）：描述需求 → LLM 生成登记代码 → staging 检查
 * （不写工作区、不渲染）。检查通过后用户点「应用到工作区」显式应用——生成的代码
 * 只有在用户确认后才进入工作区（未提交的 git 变更），dev server 不会热加载未确认
 * 的代码；应用后人工评审 diff，随仓库提交。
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
  const [applying, setApplying] = useState(false);
  const [result, setResult] = useState<GenerateResult | null>(null);
  const [appliedKey, setAppliedKey] = useState<string | null>(null);

  const generate = async () => {
    if (instruction.trim().length < 4) {
      onSaveError("先描述想要的组件（至少 4 个字）");
      return;
    }
    setBusy(true);
    setAppliedKey(null);
    try {
      const result = await api.generateComponent(instruction.trim());
      setResult(result);
    } catch (error) {
      onSaveError(describeError(error));
    } finally {
      setBusy(false);
    }
  };

  const apply = async (componentPackage: ComponentPackage) => {
    setApplying(true);
    try {
      const applied = await api.importComponentPackage(componentPackage);
      if (applied.audit_pass) {
        setAppliedKey(componentPackage.key);
        onSaved(`组件 ${componentPackage.key} 已应用到工作区（未提交，评审后随仓库提交）`);
      } else {
        onSaveError(`应用失败，已回滚工作区：\n${applied.audit ?? ""}`);
      }
    } catch (error) {
      onSaveError(describeError(error));
    } finally {
      setApplying(false);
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
          result.audit_pass && result.package ? (
            <Alert tone="success">
              组件 <b>{result.key}</b> 已生成（{result.attempts} 次尝试）并通过 staging 检查
              （TypeScript / Python / 纯度）。代码还没有进工作区——确认描述符合预期后，
              点「应用到工作区」。
              <div className="mt-2 flex items-center gap-2">
                <Button
                  variant="primary"
                  loading={applying}
                  disabled={appliedKey === result.key}
                  onClick={() => void apply(result.package!)}
                >
                  {appliedKey === result.key ? "已应用" : "应用到工作区"}
                </Button>
              </div>
              <div className="mt-1 text-xs">
                应用后代码在工作区（git 未提交）。重启开发服务后预览即可使用；评审 diff 后随仓库提交。
              </div>
            </Alert>
          ) : (
            <Alert tone="error">
              生成的组件未通过 staging 检查（{result.attempts} 次尝试）——工作区没有被修改：
              <pre className="mt-1 max-h-40 overflow-auto whitespace-pre-wrap text-xs">{result.audit}</pre>
              <div className="mt-1 text-xs">换个描述再试，或到素材页签用「导入组件」手工登记。</div>
            </Alert>
          )
        ) : null}
      </div>
    </Modal>
  );
}
