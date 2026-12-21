"use client";

import { useMemo, useState } from "react";
import { Modal } from "@/components/modal";
import { Alert, Button } from "@/components/ui";
import { defaultStarts, partsAt, shareDuration, splitSentences } from "@/lib/shots";
import type { Shot } from "@/lib/types";

/**
 * 拆分镜头（PRD §5.2.4）：旁白按句列出，勾选「新镜头从这里开始」决定在哪儿拆。
 * 第一段留在当前镜头上，其余成为紧跟其后的新镜头；下面实时预览拆出来的每一段与时长。
 */
export function SplitShotDialog({
  shot,
  busy,
  close,
  onSplit,
}: {
  shot: Shot;
  busy: boolean;
  close: () => void;
  onSplit: (parts: string[]) => void;
}) {
  const sentences = useMemo(() => splitSentences(shot.narration), [shot.narration]);
  const [starts, setStarts] = useState<boolean[]>(() => defaultStarts(sentences));
  const parts = useMemo(() => partsAt(sentences, starts), [sentences, starts]);
  // 时长预览与服务端口径一致：按字数占比分摊，每段至少 2 秒。
  const totalChars = shot.narration.replace(/\s/g, "").length;

  const toggle = (index: number) => setStarts((current) => current.map((value, i) => (i === index ? !value : value)));

  return (
    <Modal title="拆分镜头" close={close} size="wide">
      <div className="space-y-3">
        <p className="text-sm leading-6 text-muted">
          勾选「新镜头从这里开始」，旁白就按句拆成几个镜头。第一段留在当前镜头上（场景与历史保留），其余成为紧跟其后的新镜头，场景待生成。旁白变了，配音需要重新生成。
        </p>

        {sentences.length < 2 ? (
          <Alert tone="info">旁白里只有一句，没有可以拆开的位置。先在「旁白」里用标点断句，再来拆分。</Alert>
        ) : (
          <>
            <ol aria-label="旁白的每一句" className="divide-y divide-line rounded-xl border border-line bg-background">
              {sentences.map((sentence, index) => (
                <li key={index} className="px-3 py-2">
                  <label className="flex cursor-pointer items-start gap-3 text-sm">
                    <input
                      type="checkbox"
                      className="mt-1 h-4 w-4 shrink-0"
                      checked={index === 0 || starts[index]}
                      disabled={index === 0}
                      onChange={() => toggle(index)}
                      aria-label={`第 ${index + 1} 句是新镜头的开头`}
                    />
                    <span className="whitespace-pre-wrap leading-6 text-ink/90">{sentence.text}</span>
                    {index === 0 ? <span className="mt-0.5 shrink-0 text-xs text-muted/70">开头</span> : null}
                  </label>
                </li>
              ))}
            </ol>

            <section aria-label="拆分结果" className="rounded-xl border border-line bg-background p-3">
              <h3 className="mb-2 text-sm font-medium text-ink">
                拆成 <span className="text-accent-ink">{parts.length}</span> 个镜头
              </h3>
              <ol className="space-y-2">
                {parts.map((part, index) => (
                  <li key={index} className="flex items-start gap-3 text-sm">
                    <span className="w-6 shrink-0 font-mono text-xs text-muted">{String(index + 1).padStart(2, "0")}</span>
                    <span className="min-w-0 flex-1 whitespace-pre-wrap leading-6 text-ink/90">{part}</span>
                    <span className="shrink-0 font-mono text-xs text-muted">约 {shareDuration(part, totalChars, shot.duration)}s</span>
                  </li>
                ))}
              </ol>
            </section>

            <div className="flex items-center justify-end gap-2">
              <span className="mr-auto text-xs text-muted/70">时长按字数占比预估，配音后以音频长度为准。</span>
              <Button onClick={close} disabled={busy}>
                取消
              </Button>
              <Button
                variant="primary"
                loading={busy}
                disabled={busy || parts.length < 2}
                onClick={() => onSplit(parts)}
              >
                {parts.length < 2 ? "至少拆成两段" : `拆成 ${parts.length} 个镜头`}
              </Button>
            </div>
          </>
        )}
      </div>
    </Modal>
  );
}
