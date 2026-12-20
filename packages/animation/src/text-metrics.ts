/**
 * 文本的字符度量与据此做的适配（纯逻辑，不依赖 React / DOM，便于 node:test 直接跑）。
 * 与服务端 app/services/layouts.py 的 measure_em / fit_title 等价：
 * 浏览器里用真实字体度量（draw.tsx），这里的估算用于 SSR、Node 与两侧保持一致的几何判断。
 */

import type { TypeTokenName } from "@videomaker/scene-dsl";
import type { DesignTokens } from "./tokens";

const CJK = /[\u2e80-\u9fff\uf900-\ufaff\uff00-\uffef\u3000-\u303f]/;
const WIDE_SYMBOL = /[\u2190-\u21ff\u2200-\u22ff\u27f0-\u27ff]/;

/** 粗略估算文本宽度（em 倍数）：CJK/全角约 1em，数学符号约 0.8em，其余约 0.55em。 */
export function measureEm(text: string): number {
  let em = 0;
  for (const ch of text) {
    if (ch === " ") em += 0.3;
    else if (CJK.test(ch)) em += 1;
    else if (WIDE_SYMBOL.test(ch)) em += 0.8;
    else em += 0.55;
  }
  return em;
}

/** 标题在标题区放不下时依次退让的字阶：从「镜头标题」逐级变小，最小到正文字号。 */
const TITLE_FALLBACKS: TypeTokenName[] = ["title", "subtitle", "callout", "body"];
/** 单行标题的盒子高度（标题区里上下留白之后的高度）。 */
const TITLE_MIN_HEIGHT = 90;

export interface TitleFit {
  text: string;
  fontSize: TypeTokenName;
  /** 盒子高度：单行 90，随行数长高，不超过标题区。 */
  height: number;
}

/**
 * 让标题放得进标题区（zones.title）。
 *
 * 标题区只有 130px 高：「title」字号一行放得下约 16 个字，更长的标题折成两行就超出了，
 * 布局检查会判「文本高度超过容器」，模型产出的场景白白重试。放不下时逐级换小一档的字阶
 * （仍是可读的字号以上），盒子随行数长高；极长的标题退到最小一档后按容量截断。
 * 与服务端 fit_title 等价：行数按略窄的宽度估，两侧的文本度量有出入，留 5% 余量免得差一行。
 */
export function fitTitle(textValue: string, tokens: DesignTokens): TitleFit {
  const zone = tokens.zones.title;
  const lineHeight = tokens.lineHeight.normal;
  const usable = zone.width * 0.95;
  const linesOf = (value: string, size: number) => Math.max(1, Math.ceil((measureEm(value) * size) / usable));
  const boxHeight = (needed: number) => Math.min(zone.height, Math.max(TITLE_MIN_HEIGHT, Math.ceil(needed) + 8));

  for (const name of TITLE_FALLBACKS) {
    const size = tokens.type[name];
    const needed = linesOf(textValue, size) * size * lineHeight;
    if (needed <= zone.height) return { text: textValue, fontSize: name, height: boxHeight(needed) };
  }

  // 最小一档也放不下：按这一档在标题区里的容量截断，留一个字给省略号。
  const size = tokens.type.body;
  const maxLines = Math.max(1, Math.floor(zone.height / (size * lineHeight)));
  const budget = usable * maxLines - size;
  let kept = "";
  let used = 0;
  for (const ch of textValue) {
    const width = measureEm(ch) * size;
    if (used + width > budget) break;
    kept += ch;
    used += width;
  }
  return { text: `${kept.trimEnd()}…`, fontSize: "body", height: boxHeight(maxLines * size * lineHeight) };
}
