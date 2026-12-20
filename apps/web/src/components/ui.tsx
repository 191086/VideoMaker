"use client";

import type { ButtonHTMLAttributes, InputHTMLAttributes, ReactNode, SelectHTMLAttributes, TextareaHTMLAttributes } from "react";
import { cn } from "@/lib/utils";
import { Icon } from "./icon";

type Variant = "primary" | "secondary" | "ghost" | "danger";

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: "sm" | "md";
  loading?: boolean;
}

const VARIANTS: Record<Variant, string> = {
  primary: "bg-accent text-[#18200e] font-bold hover:bg-[#e3ff9e] disabled:bg-[#81876f] disabled:text-[#3a3f31]",
  secondary: "border border-line bg-panel text-ink hover:bg-hover disabled:text-muted",
  ghost: "bg-transparent text-muted hover:bg-hover hover:text-ink disabled:text-muted/50",
  danger: "bg-transparent text-danger hover:bg-danger/10 disabled:text-danger/40",
};

export function Button({ variant = "secondary", size = "md", loading, className, children, disabled, ...rest }: ButtonProps) {
  return (
    <button
      className={cn(
        "inline-flex items-center justify-center gap-2 rounded-lg font-medium transition disabled:cursor-not-allowed whitespace-nowrap",
        size === "sm" ? "min-h-9 px-3 text-sm" : "min-h-11 px-4 text-sm",
        VARIANTS[variant],
        className,
      )}
      disabled={disabled || loading}
      {...rest}
    >
      {loading ? <Spinner className={size === "sm" ? "h-3.5 w-3.5" : "h-4 w-4"} /> : null}
      {children}
    </button>
  );
}

/** 与 Figma 原型一致的快捷类：安静按钮（无边框、悬停变亮）。 */
export const quietButton =
  "inline-flex min-h-11 items-center justify-center gap-2 rounded-lg px-3 text-sm font-medium text-muted hover:bg-hover hover:text-ink";

export const iconButton =
  "inline-grid size-11 shrink-0 place-items-center rounded-lg text-muted hover:bg-hover hover:text-ink";

export const fieldClass = "min-h-11 w-full rounded-lg border border-line bg-background px-3 py-2.5 text-sm text-ink placeholder:text-muted";

export function Spinner({ className }: { className?: string }) {
  return (
    <svg className={cn("animate-spin", className)} viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
      <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 0 1 8-8v4a4 4 0 0 0-4 4H4z" />
    </svg>
  );
}

export function Input({ className, ...rest }: InputHTMLAttributes<HTMLInputElement>) {
  return <input className={cn(fieldClass, className)} {...rest} />;
}

export function Textarea({ className, ...rest }: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea className={cn(fieldClass, "py-2.5", className)} {...rest} />;
}

/** 下拉框：原生箭头贴边且位置不可控，改用 appearance-none + 绝对定位的 chevron。
 *  className 作用于 select 本体（可覆盖 fieldClass）；需控制外层定位容器（如 flex-1）时传 wrapperClassName。 */
export function Select({ className, wrapperClassName, children, ...rest }: SelectHTMLAttributes<HTMLSelectElement> & { wrapperClassName?: string }) {
  return (
    <span className={cn("relative block", wrapperClassName)}>
      <select className={cn(fieldClass, "cursor-pointer appearance-none pr-9", className)} {...rest}>
        {children}
      </select>
      <Icon name="down" size={16} className="pointer-events-none absolute top-1/2 right-3 -translate-y-1/2 text-muted" />
    </span>
  );
}

export function Field({ label, hint, children, className }: { label: string; hint?: string; children: ReactNode; className?: string }) {
  return (
    <label className={cn("block text-sm text-muted", className)}>
      <span className="mb-1 block">
        {label}
        {hint ? <span className="ml-1 text-muted/70">{hint}</span> : null}
      </span>
      {children}
    </label>
  );
}

/** 带 label 的数字输入：清空时回传 undefined（表示用默认值）。 */
export function NumberField({
  label,
  hint,
  value,
  onChange,
  step = 1,
}: {
  label: string;
  hint?: string;
  value: unknown;
  onChange: (value: number | undefined) => void;
  step?: number;
}) {
  return (
    <Field label={label} hint={hint}>
      <Input type="number" step={step} value={typeof value === "number" ? value : ""} onChange={(event) => onChange(event.target.value === "" ? undefined : Number(event.target.value))} />
    </Field>
  );
}

/** 带 label 的单行文本输入：清空时回传 undefined。 */
export function TextField({ label, value, onChange }: { label: string; value: unknown; onChange: (value: string | undefined) => void }) {
  return (
    <Field label={label}>
      <Input value={typeof value === "string" ? value : ""} onChange={(event) => onChange(event.target.value || undefined)} />
    </Field>
  );
}

/** 分段单选（原生 radio 包在 label 里，键盘与读屏语义免费）。 */
export function Segmented<T extends string>({ name, value, options, onChange, className }: {
  name: string;
  value: T;
  options: { value: T; label: string; icon?: string }[];
  onChange: (value: T) => void;
  className?: string;
}) {
  return (
    <div role="radiogroup" aria-label={name} className={cn("grid gap-2.5", className)}>
      {options.map((option) => {
        const selected = option.value === value;
        return (
          <label
            key={option.value}
            className={cn(
              "flex min-h-11 cursor-pointer items-center gap-2.5 rounded-lg border px-4 text-sm font-medium transition has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-current",
              selected ? "border-accent/40 bg-selected text-accent-ink" : "border-line text-ink hover:bg-hover",
            )}
          >
            <input type="radio" name={name} value={option.value} checked={selected} onChange={() => onChange(option.value)} className="sr-only" />
            {option.icon ? <Icon name={option.icon} /> : null}
            <span>{option.label}</span>
            {selected ? <Icon name="check" size={16} className="ml-auto" /> : null}
          </label>
        );
      })}
    </div>
  );
}

/** 开关：role=switch 的按钮，可选文字标签（如「开启 / 关闭」）。 */
export function Switch({ checked, onCheckedChange, label, className }: {
  checked: boolean;
  onCheckedChange: (checked: boolean) => void;
  label?: string;
  className?: string;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      onClick={() => onCheckedChange(!checked)}
      className={cn("inline-flex min-h-11 items-center justify-center gap-2.5 rounded-lg border border-line bg-background px-3.5 text-sm font-medium text-ink", className)}
    >
      {label ? <span>{label}</span> : null}
      <span aria-hidden className={cn("relative inline-flex h-5 w-9 shrink-0 rounded-full transition-colors", checked ? "bg-accent" : "bg-muted/30")}>
        <span className={cn("absolute top-0.5 left-0.5 size-4 rounded-full bg-white shadow-sm transition-transform", checked && "translate-x-4")} />
      </span>
    </button>
  );
}

const STATUS_STYLES: Record<string, string> = {
  draft: "bg-hover text-muted",
  planned: "bg-warning-panel text-warning",
  scripted: "bg-warning-panel text-warning",
  storyboarded: "bg-warning-panel text-warning",
  exported: "bg-success-panel text-success",
  ok: "bg-success-panel text-success",
  error: "bg-danger/10 text-danger",
  none: "bg-hover text-muted",
  pending: "bg-hover text-muted",
  running: "bg-warning-panel text-warning",
  succeeded: "bg-success-panel text-success",
  failed: "bg-danger/10 text-danger",
};

export const STATUS_LABELS: Record<string, string> = {
  draft: "草稿",
  planned: "已策划",
  scripted: "已生成脚本",
  storyboarded: "已生成分镜",
  exported: "已导出",
  ok: "场景就绪",
  error: "场景有误",
  none: "待生成",
  pending: "排队中",
  running: "渲染中",
  succeeded: "已完成",
  failed: "失败",
};

export function Badge({ status, label, className }: { status: string; label?: string; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded px-1.5 py-0.5 text-xs font-medium",
        STATUS_STYLES[status] ?? STATUS_STYLES.draft,
        className,
      )}
    >
      <span className="size-1.5 rounded-full bg-current" />
      {label ?? STATUS_LABELS[status] ?? status}
    </span>
  );
}

export function ProgressBar({ value, className }: { value: number; className?: string }) {
  return (
    <div className={cn("h-1.5 w-full overflow-hidden rounded-full bg-hover", className)}>
      <div className="h-full rounded-full bg-accent transition-all" style={{ width: `${Math.round(Math.min(1, Math.max(0, value)) * 100)}%` }} />
    </div>
  );
}

export function Alert({ tone = "error", children }: { tone?: "error" | "warning" | "info" | "success"; children: ReactNode }) {
  const styles = {
    error: "border-danger/40 bg-danger/10 text-danger",
    warning: "border-warning/40 bg-warning-panel text-warning",
    info: "border-line bg-panel text-muted",
    success: "border-success/40 bg-success-panel text-success",
  }[tone];
  return <div className={cn("rounded-lg border px-3 py-2 text-sm", styles)}>{children}</div>;
}

export function formatTime(seconds: number): string {
  const safe = Number.isFinite(seconds) ? seconds : 0;
  return `${safe.toFixed(2)}s`;
}
