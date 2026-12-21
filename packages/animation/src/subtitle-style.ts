/**
 * 字幕样式（PRD §5.7.2）：位置 / 字体 / 颜色 / 字号 / 描边 / 关键词高亮 / 动画。
 *
 * 样式是项目级的数据（存 Project，渲染时作为 props 传给字幕层），不是 Scene DSL 的一部分；
 * 纯逻辑放在这里便于 node:test 直接加载，不依赖 JSX。
 */

/** 项目级字幕样式；所有字段可选，缺省值与没有样式时的渲染完全一致。 */
export interface SubtitleStyle {
  /** 显示位置：底部（默认，避开平台 UI 遮挡区）或顶部。 */
  position?: "bottom" | "top";
  /** 字族：sans（默认，设计令牌）或 serif（宋体系，设计令牌）。 */
  font?: "sans" | "serif";
  /** 文字颜色：设计令牌名或 #RRGGBB（默认 white）。 */
  color?: string;
  /** 字号（px，默认取字阶 subtitle）。 */
  size?: number;
  /** 描边颜色；不设则不描边。 */
  strokeColor?: string | null;
  /** 描边宽度（px，设了描边颜色时默认 3）。 */
  strokeWidth?: number;
  /** 关键词高亮颜色（默认 accent）。 */
  highlightColor?: string | null;
  /** 要高亮的关键词：按出现位置切分文字，命中处整段染色。 */
  highlightWords?: string[];
  /** 入场动画：无（默认）/ 淡入 / 从下方升起。 */
  animation?: "none" | "fade" | "rise";
}

export interface HighlightSpan {
  text: string;
  /** 命中关键词：渲染时用高亮颜色。 */
  hit: boolean;
}

/**
 * 把一行文字按关键词切成染色片段：最早命中的关键词优先，同长度时按词表顺序，
 * 命中处向后扩展到关键词结束（其余文字保持默认颜色）。
 */
export function highlightSegments(line: string, words: readonly string[]): HighlightSpan[] {
  const needles = words
    .map((word) => word.trim())
    .filter((word) => word.length > 0 && line.includes(word))
    .sort((a, b) => a.length - b.length)
    .reverse();
  if (needles.length === 0) return line ? [{ text: line, hit: false }] : [];

  const spans: HighlightSpan[] = [];
  let rest = line;
  while (rest) {
    // 找最早出现的关键词；并列时取更长的（更具体的词优先）。
    let best = -1;
    let bestWord = "";
    for (const word of needles) {
      const at = rest.indexOf(word);
      if (at >= 0 && (best < 0 || at < best || (at === best && word.length > bestWord.length))) {
        best = at;
        bestWord = word;
      }
    }
    if (best < 0) {
      spans.push({ text: rest, hit: false });
      break;
    }
    if (best > 0) spans.push({ text: rest.slice(0, best), hit: false });
    // 空片段（命中在行首 / 结尾）不产生 tspan。
    spans.push({ text: bestWord, hit: true });
    rest = rest.slice(best + bestWord.length);
  }
  return spans;
}

/** 关键词是否会在任意一条字幕里命中（宿主据此提示「没有可高亮的词」）。 */
export function anyHit(cues: readonly { text: string }[], words: readonly string[]): boolean {
  return cues.some((cue) => highlightSegments(cue.text, words).some((span) => span.hit));
}
