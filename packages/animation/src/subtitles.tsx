import { MultilineText, SANS_FONT, splitLines } from "./draw";
import { LINE_HEIGHT, TYPE } from "./theme";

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
}

/**
 * 字幕层：画布底部安全区内、带半透明底衬的多行文本。
 * web 预览与 Remotion 成片使用同一实现，保证预览与导出一致。
 */
export function SubtitleLayer({ cues, time, width, height }: SubtitleLayerProps) {
  const cue = activeCue(cues, time);
  if (!cue) return null;

  const fontSize = TYPE.subtitle;
  const lineHeight = fontSize * LINE_HEIGHT.loose;
  const maxWidth = width * 0.84;
  const lines = splitLines(cue.text, maxWidth, fontSize, "medium", SANS_FONT);
  const blockH = lines.length * lineHeight + fontSize * 0.5;
  // 字幕块底部位于画面高度 85.5% 处，避开竖屏底部 UI 遮挡区。
  const y0 = height * 0.855 - blockH;

  return (
    <g>
      <rect x={width * 0.08} y={y0} width={maxWidth} height={blockH} rx={fontSize * 0.3} fill="#000000" fillOpacity={0.55} />
      <MultilineText
        x={width / 2}
        y={y0 + fontSize * 0.95}
        text={cue.text}
        fontSize={fontSize}
        maxWidth={maxWidth}
        fill="#FFFFFF"
        fontFamily="Inter, 'PingFang SC', 'Microsoft YaHei', sans-serif"
        fontWeight="medium"
        textAnchor="middle"
        lineHeight={LINE_HEIGHT.loose}
      />
    </g>
  );
}
