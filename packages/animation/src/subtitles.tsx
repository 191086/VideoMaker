import { measureTextWidth, splitLines } from "./draw";
import { clamp01 } from "./timing";
import { resolveColor, type DesignTokens } from "./tokens";
import { highlightSegments, type SubtitleStyle } from "./subtitle-style";

/** 字幕条目。时间单位：秒。 */
export interface SubtitleCue {
  start: number;
  end: number;
  text: string;
}

/** edge-tts 的词级时间戳，供动画锚点与字幕对齐使用。 */
export interface WordCue {
  start: number;
  end: number;
  text: string;
}

export function activeCue(cues: SubtitleCue[] | undefined, time: number): SubtitleCue | undefined {
  if (!cues) return undefined;
  return cues.find((c) => time >= c.start && time < c.end);
}

interface SubtitleLayerProps {
  cues: SubtitleCue[];
  time: number;
  width: number;
  height: number;
  /** 字幕使用的设计令牌：字族、字阶、行高与底衬颜色。 */
  tokens: DesignTokens;
  /** 项目级字幕样式（PRD §5.7.2）；不传或字段缺省时与原有渲染完全一致。 */
  style?: SubtitleStyle;
}

/** 入场动画的时长取动效令牌（短刻度）。 */

/**
 * 字幕层：画布底部安全区内、带半透明底衬的多行文本。
 * web 预览与 Remotion 成片使用同一实现，保证预览与导出一致。
 */
export function SubtitleLayer({ cues, time, width, height, tokens, style }: SubtitleLayerProps) {
  const cue = activeCue(cues, time);
  if (!cue) return null;

  const fontSize = style?.size ?? tokens.type.subtitle;
  const lineHeight = fontSize * tokens.lineHeight.loose;
  const fontFamily = style?.font === "serif" ? tokens.font.serif : tokens.font.sans;
  // null（显式关闭）与 undefined（未设）都走缺省值。
  const orUndefined = (value: string | null | undefined) => value ?? undefined;
  const fill = resolveColor(orUndefined(style?.color), tokens) ?? tokens.color.white;
  const words = style?.highlightWords ?? [];
  const highlight = resolveColor(orUndefined(style?.highlightColor), tokens) ?? tokens.color.accent;
  const strokeColor = resolveColor(orUndefined(style?.strokeColor), tokens);
  const strokeWidth = strokeColor ? style?.strokeWidth ?? 3 : 0;

  // 字幕块的宽度与落点随画幅走（竖屏避开底部 UI 遮挡区，横屏贴近底边）；顶部位置贴安全区上缘。
  const placement = tokens.layouts.subtitle;
  const maxWidth = width * placement.widthRatio;
  const lines = splitLines(cue.text, maxWidth, fontSize, tokens.weight.medium, fontFamily);
  const blockH = lines.length * lineHeight + fontSize * 0.5;
  const y0 =
    style?.position === "top" ? tokens.safeArea.top : height * placement.bottomRatio - blockH;

  // 入场动画（PRD §5.7.2）：淡入或从下方升起，时长取动效令牌；none 与未设时立即完整显示。
  const appear =
    style?.animation === "fade" || style?.animation === "rise"
      ? clamp01((time - cue.start) / tokens.duration.short)
      : 1;
  const rise = style?.animation === "rise" ? (1 - appear) * 12 : 0;

  return (
    <g opacity={appear} transform={rise ? `translate(0 ${rise})` : undefined}>
      <rect x={width * placement.insetRatio} y={y0} width={maxWidth} height={blockH} rx={fontSize * 0.3} fill={tokens.color.black} fillOpacity={0.55} />
      {lines.map((line, index) => {
        const baseline = y0 + fontSize * 0.95 + index * lineHeight;
        // 关键词高亮：按词表把这一行切成染色片段（宽度不同的片段用 textAnchor 处理会偏，改从行首排版再整体居中）。
        const spans = highlightSegments(line, words);
        const weightOf = (hit: boolean) => (hit ? tokens.weight.strong : tokens.weight.medium);
        const widthOf = (span: { text: string; hit: boolean }) =>
          measureTextWidth(span.text, fontSize, weightOf(span.hit) as "normal" | "medium" | "bold", fontFamily);
        const total = spans.reduce((sum, span) => sum + widthOf(span), 0);
        let cursor = width / 2 - total / 2;
        return (
          <text
            key={index}
            y={baseline}
            fontSize={fontSize}
            fontFamily={fontFamily}
            textAnchor="start"
            stroke={strokeColor}
            strokeWidth={strokeWidth || undefined}
            strokeLinejoin="round"
            paintOrder="stroke"
          >
            {spans.map((span, spanIndex) => {
              const x = cursor;
              cursor += widthOf(span);
              return (
                <tspan
                  key={spanIndex}
                  x={x}
                  fill={span.hit ? highlight : fill}
                  fontWeight={weightOf(span.hit)}
                >
                  {span.text}
                </tspan>
              );
            })}
          </text>
        );
      })}
    </g>
  );
}
