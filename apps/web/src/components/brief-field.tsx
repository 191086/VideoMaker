"use client";

import { ORIGIN_LABELS } from "@/lib/brief";
import type { FieldOrigin } from "@/lib/types";
import { cn } from "@/lib/utils";

/**
 * 创作要求里一个字段的标签 + 来源标记：区分用户显式填写的与 AI 推断的（PRD §5.2.1）。
 * origin 为 null 表示这个字段还没有来源可标（用户既没填、AI 也没推断过），只显示标签。
 */
export function BriefFieldLabel({ label, origin }: { label: string; origin: FieldOrigin | null }) {
  return (
    <span className="mb-1 flex items-center gap-1.5">
      {label}
      {origin ? (
        <span
          className={cn("rounded px-1 py-px text-[11px] font-normal", origin === "inferred" ? "bg-selected text-accent-ink" : "bg-hover text-muted")}
          title={origin === "inferred" ? "AI 从输入里推断的，可以直接修改" : "你填写或修改过的"}
        >
          {ORIGIN_LABELS[origin]}
        </span>
      ) : null}
    </span>
  );
}
