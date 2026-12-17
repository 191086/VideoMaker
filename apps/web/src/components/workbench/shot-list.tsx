"use client";

import { Button, Badge, STATUS_LABELS } from "@/components/ui";
import { cn } from "@/lib/utils";
import type { Shot } from "@/lib/types";

interface ShotListProps {
  shots: Shot[];
  selectedId: string | null;
  onSelect: (id: string) => void;
  onMove: (id: string, direction: -1 | 1) => void;
  onDelete: (id: string) => void;
  onAdd: () => void;
  disabled?: boolean;
}

export function ShotList({ shots, selectedId, onSelect, onMove, onDelete, onAdd, disabled }: ShotListProps) {
  return (
    <div className="flex h-full flex-col">
      <div className="mb-2 flex items-center justify-between px-1">
        <span className="text-xs font-medium text-slate-400">分镜 · {shots.length}</span>
        <Button size="sm" variant="ghost" onClick={onAdd} disabled={disabled}>
          + 新增
        </Button>
      </div>
      <ul className="flex-1 space-y-1 overflow-y-auto pr-1">
        {shots.map((shot, index) => (
          <li
            key={shot.id}
            onClick={() => onSelect(shot.id)}
            className={cn(
              "group cursor-pointer rounded-lg border px-3 py-2 transition",
              selectedId === shot.id ? "border-indigo-500 bg-indigo-500/10" : "border-slate-800 bg-slate-900/60 hover:border-slate-700",
            )}
          >
            <div className="flex items-center gap-2">
              <span className="w-5 text-xs text-slate-500">{index + 1}</span>
              <span className="min-w-0 flex-1 truncate text-sm">{shot.title || "未命名分镜"}</span>
              <Badge status={shot.dsl_status} label={shot.dsl_status === "ok" ? "✓" : STATUS_LABELS[shot.dsl_status]} />
            </div>
            <div className="mt-1 flex items-center gap-2 pl-7 text-xs text-slate-500">
              <span>{shot.duration.toFixed(1)}s</span>
              <span>{shot.has_audio ? "🎙 已配音" : "未配音"}</span>
              <span className="ml-auto flex gap-1 opacity-0 transition group-hover:opacity-100">
                <button
                  type="button"
                  className="rounded px-1 hover:bg-slate-700"
                  onClick={(e) => {
                    e.stopPropagation();
                    onMove(shot.id, -1);
                  }}
                  disabled={index === 0 || disabled}
                  aria-label="上移"
                >
                  ↑
                </button>
                <button
                  type="button"
                  className="rounded px-1 hover:bg-slate-700"
                  onClick={(e) => {
                    e.stopPropagation();
                    onMove(shot.id, 1);
                  }}
                  disabled={index === shots.length - 1 || disabled}
                  aria-label="下移"
                >
                  ↓
                </button>
                <button
                  type="button"
                  className="rounded px-1 text-rose-400 hover:bg-rose-500/10"
                  onClick={(e) => {
                    e.stopPropagation();
                    onDelete(shot.id);
                  }}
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
