"use client";

import { artColors, type Art } from "./artwork";
import { Icon } from "./icon";
import { quietButton } from "./ui";

export interface Template {
  art: Art;
  name: string;
  desc: string;
  type: string;
  symbol: string;
}

export const TEMPLATES: Template[] = [
  { art: "gradient", name: "梯度下降", desc: "损失曲线与参数迭代", type: "数学推导", symbol: "∂" },
  { art: "attention", name: "Attention 机制", desc: "Q、K、V 与注意力权重", type: "模型结构", symbol: "✧" },
  { art: "conv", name: "CNN 卷积", desc: "滑动卷积核与特征图", type: "神经网络", symbol: "▦" },
  { art: "nms", name: "NMS 筛选", desc: "检测框与重叠阈值", type: "算法流程", symbol: "◇" },
];

export function TemplateSection({
  compact = false,
  openLibrary,
  choose,
}: {
  compact?: boolean;
  openLibrary?: () => void;
  choose: (template: Template) => void;
}) {
  return (
    <section className="mt-6">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-xl font-bold tracking-tight">动画模板</h2>
          <p className="mt-1 text-sm text-muted">可复用的算法演示，换个主题就能开始。</p>
        </div>
        {compact && openLibrary ? (
          <button type="button" className={quietButton} onClick={openLibrary}>
            浏览全部
            <Icon name="right" size={16} />
          </button>
        ) : null}
      </div>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4 2xl:gap-4">
        {TEMPLATES.map((t) => (
          <button
            key={t.art}
            type="button"
            onClick={() => choose(t)}
            className="group flex min-w-0 items-center gap-3 rounded-xl border border-line bg-panel p-3 text-left transition-colors hover:border-[#555a51]"
          >
            <span
              className="grid size-11 shrink-0 place-items-center rounded-lg border font-mono text-[25px] leading-none"
              style={{
                color: artColors[t.art],
                borderColor: `${artColors[t.art]}45`,
                background: `linear-gradient(${artColors[t.art]}17, ${artColors[t.art]}17), #17181b`,
              }}
            >
              {t.symbol}
            </span>
            <span className="min-w-0 flex-1">
              <span className="block text-sm font-bold">{t.name}</span>
              <span className="mt-1 block text-sm leading-snug text-muted">{compact ? t.desc : `${t.type} · ${t.desc}`}</span>
            </span>
            <span className="text-muted transition-colors group-hover:text-accent-ink">
              <Icon name="right" size={15} />
            </span>
          </button>
        ))}
      </div>
    </section>
  );
}
