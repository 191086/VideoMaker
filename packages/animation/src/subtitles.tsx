import { MultilineText, splitLines } from "./draw";
import type { DesignTokens } from "./tokens";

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
}

/**
 * 字幕层：画布底部安全区内、带半透明底衬的多行文本。
 * web 预览与 Remotion 成片使用同一实现，保证预览与导出一致。
 */
export function SubtitleLayer({ cues, time, width, height, tokens }: SubtitleLayerProps) {
  const cue = activeCue(cues, time);
  if (!cue) return null;

  const fontSize = tokens.type.subtitle;
  const lineHeight = fontSize * tokens.lineHeight.loose;
  // 字幕块的宽度与落点随画幅走（竖屏避开底部 UI 遮挡区，横屏贴近底边）。
  const placement = tokens.layouts.subtitle;
  const maxWidth = width * placement.widthRatio;
  const lines = splitLines(cue.text, maxWidth, fontSize, tokens.weight.medium, tokens.font.sans);
  const blockH = lines.length * lineHeight + fontSize * 0.5;
  const y0 = height * placement.bottomRatio - blockH;

  return (
    <g>
      <rect x={width * placement.insetRatio} y={y0} width={maxWidth} height={blockH} rx={fontSize * 0.3} fill={tokens.color.black} fillOpacity={0.55} />
      <MultilineText
        x={width / 2}
        y={y0 + fontSize * 0.95}
        text={cue.text}
        fontSize={fontSize}
        maxWidth={maxWidth}
        fill={tokens.color.white}
        fontFamily={tokens.font.sans}
        fontWeight={tokens.weight.medium}
        textAnchor="middle"
        lineHeight={tokens.lineHeight.loose}
      />
    </g>
  );
}
