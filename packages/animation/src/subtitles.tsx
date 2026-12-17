import { SANS_FONT, splitLines } from "./draw";

/** 字幕条目。时间单位：秒。 */
export interface SubtitleCue {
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

  const fontSize = Math.round(height * 0.026);
  const lineHeight = fontSize * 1.35;
  const maxWidth = width * 0.84;
  const lines = splitLines(cue.text, maxWidth, fontSize);
  const blockH = lines.length * lineHeight + fontSize * 0.5;
  // 字幕块底部位于画面高度 85.5% 处，避开竖屏底部 UI 遮挡区。
  const y0 = height * 0.855 - blockH;

  return (
    <g>
      <rect x={width * 0.08} y={y0} width={maxWidth} height={blockH} rx={fontSize * 0.3} fill="#000000" fillOpacity={0.55} />
      <text x={width / 2} y={y0 + fontSize * 0.95} textAnchor="middle" fontSize={fontSize} fill="#FFFFFF" fontFamily={SANS_FONT} fontWeight="medium">
        {lines.map((line, i) => (
          <tspan key={i} x={width / 2} dy={i === 0 ? 0 : lineHeight}>
            {line}
          </tspan>
        ))}
      </text>
    </g>
  );
}
