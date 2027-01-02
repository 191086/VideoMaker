"use client";

import { Icon } from "@/components/icon";
import { Badge, STATUS_LABELS, iconButton } from "@/components/ui";
import { cn } from "@/lib/utils";
import type { Shot, TransitionType } from "@/lib/types";

const TRANSITION_LABELS: Record<Exclude<TransitionType, "none">, string> = {
  fade: "淡入",
  slide: "滑入",
  wipe: "擦除",
};

interface ShotListProps {
  shots: Shot[];
  selectedId: string | null;
  /** 配音任务正在配的这一镜：卡片状态显示「配音中…」（Part B §6.3）。 */
  voicingShotId?: string | null;
  onSelect: (id: string) => void;
  onMove: (id: string, direction: -1 | 1) => void;
  onDelete: (id: string) => void;
  onAdd: () => void;
  disabled?: boolean;
}

export function ShotList({ shots, selectedId, voicingShotId, onSelect, onMove, onDelete, onAdd, disabled }: ShotListProps) {
  return (
    <div className="flex h-full flex-col rounded-xl border border-line bg-panel p-3">
      <div className="mb-2 flex items-center justify-between px-1">
        <span className="text-base font-bold">
          分镜 <span className="text-muted">{shots.length}</span>
        </span>
        <button type="button" className={iconButton} onClick={onAdd} disabled={disabled} aria-label="添加分镜">
          <Icon name="plus" />
        </button>
      </div>
      <ul className="grid flex-1 grid-cols-1 content-start gap-2 overflow-y-auto pr-1">
        {shots.map((shot, index) => (
          <li key={shot.id} className="group">
            <button
              type="button"
              aria-pressed={shot.id === selectedId}
              onClick={() => onSelect(shot.id)}
              className={cn(
                "flex min-h-14 w-full items-center gap-2 rounded-lg border p-2 text-left text-sm transition-colors",
                shot.id === selectedId ? "border-[#677b41] bg-selected text-accent-ink" : "border-line bg-background text-muted hover:text-ink",
              )}
            >
              <span className="font-mono">{String(index + 1).padStart(2, "0")}</span>
              <span className="min-w-0 flex-1 truncate">{shot.title || "未命名分镜"}</span>
              {shot.transition && shot.transition !== "none" ? (
                <span className="shrink-0 rounded bg-hover px-1 py-0.5 text-[11px] text-muted" title={`入场转场：${TRANSITION_LABELS[shot.transition]}`}>
                  {TRANSITION_LABELS[shot.transition]}
                </span>
              ) : null}
              <Badge status={shot.dsl_status} label={shot.dsl_status === "ok" ? "✓" : STATUS_LABELS[shot.dsl_status]} />
              <span className="shrink-0">{shot.duration.toFixed(1)}s</span>
            </button>
            <div className="mt-1 flex items-center gap-1 pl-2 text-xs text-muted">
              <span className={voicingShotId === shot.id ? "text-accent-ink" : undefined}>
                {voicingShotId === shot.id ? "配音中…" : shot.has_audio ? "已配音" : "未配音"}
              </span>
              <span className="ml-auto flex gap-0.5 opacity-0 transition group-hover:opacity-100 focus-within:opacity-100">
                <button
                  type="button"
                  className="rounded px-1.5 hover:bg-hover hover:text-ink"
                  onClick={() => onMove(shot.id, -1)}
                  disabled={index === 0 || disabled}
                  aria-label="上移"
                >
                  ↑
                </button>
                <button
                  type="button"
                  className="rounded px-1.5 hover:bg-hover hover:text-ink"
                  onClick={() => onMove(shot.id, 1)}
                  disabled={index === shots.length - 1 || disabled}
                  aria-label="下移"
                >
                  ↓
                </button>
                <button
                  type="button"
                  className="rounded px-1.5 text-danger hover:bg-danger/10"
                  onClick={() => onDelete(shot.id)}
                  disabled={disabled}
                  aria-label="删除分镜"
                >
                  ✕
                </button>
              </span>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}
