"use client";

import { Icon } from "@/components/icon";
import { Input, iconButton } from "@/components/ui";

interface StringListEditorProps {
  /** 无障碍名称的前缀：第 n 项的 aria-label 是 `${label} ${n}`。 */
  label: string;
  items: string[];
  placeholder?: string;
  addLabel: string;
  maxItems?: number;
  disabled?: boolean;
  onChange: (items: string[]) => void;
}

/** 一组单行文本（创作要求的内容重点等）：可增删，顺序即输入顺序。空项由宿主在提交前整理。 */
export function StringListEditor({ label, items, placeholder, addLabel, maxItems, disabled, onChange }: StringListEditorProps) {
  const full = maxItems !== undefined && items.length >= maxItems;
  return (
    <div className="space-y-1.5">
      {items.map((item, index) => (
        <div key={index} className="flex items-center gap-2">
          <span className="w-5 shrink-0 text-right font-mono text-xs text-muted">{index + 1}</span>
          <Input
            value={item}
            aria-label={`${label} ${index + 1}`}
            placeholder={placeholder}
            title={item}
            className="truncate"
            onChange={(event) => onChange(items.map((current, i) => (i === index ? event.target.value : current)))}
          />
          <button type="button" className={iconButton} aria-label={`删除第 ${index + 1} 条`} onClick={() => onChange(items.filter((_, i) => i !== index))}>
            <Icon name="close" size={14} />
          </button>
        </div>
      ))}
      <button
        type="button"
        disabled={disabled || full}
        onClick={() => onChange([...items, ""])}
        className="rounded-md px-2 py-1 text-xs text-accent-ink hover:bg-selected disabled:opacity-40"
      >
        + {addLabel}
      </button>
    </div>
  );
}
