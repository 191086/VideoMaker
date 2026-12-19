import type { ElementComponent } from "../registry";
import { MATH_FONT, SANS_FONT, MultilineText, fitFontSize, splitLines } from "../draw";
import { COLOR, LINE_HEIGHT, TYPE } from "../theme";

const alignProps = (align: "left" | "center" | "right" | undefined, width: number) =>
  align === "center"
    ? { x: width / 2, anchor: "middle" as const }
    : align === "right"
      ? { x: width, anchor: "end" as const }
      : { x: 0, anchor: "start" as const };

/** 盒内文本的垂直对齐：返回首行基线 y。 */
function firstBaseline(
  valign: "top" | "middle" | "bottom" | undefined,
  height: number,
  blockHeight: number,
  fontSize: number,
): number {
  if (valign === "middle") return (height - blockHeight) / 2 + fontSize * 0.85;
  if (valign === "bottom") return height - fontSize * 0.2 - (blockHeight - fontSize);
  return fontSize;
}

/** 文本 / 标题组件（DSL type: `text`），按宽度自动换行。 */
export const TextBox: ElementComponent<"text"> = ({ element, state }) => {
  const { props } = element;
  const fontSize = props.fontSize ?? TYPE.subtitle;
  const { x, anchor } = alignProps(props.align, props.width);
  const text = state.text ?? props.text;
  const lines = splitLines(text, props.width, fontSize, props.fontWeight);
  const lineHeight = fontSize * LINE_HEIGHT.normal;
  const blockHeight = lines.length * lineHeight;
  const baseline = firstBaseline(props.valign, props.height, blockHeight, fontSize);

  return (
    <g>
      {/* fill 在 text 上表示底衬（卡片 / token chip），文字颜色始终用 color。 */}
      {props.fill ? (
        <rect
          x={0}
          y={0}
          width={props.width}
          height={props.height}
          rx={props.radius ?? 12}
          fill={props.fill}
          stroke={props.stroke ?? "none"}
          strokeWidth={props.strokeWidth ?? 0}
        />
      ) : null}
      <MultilineText
        x={x}
        y={baseline}
        text={text}
        fontSize={fontSize}
        maxWidth={props.width}
        fill={props.color ?? COLOR.text}
        fontFamily={SANS_FONT}
        fontWeight={props.fontWeight ?? "normal"}
        textAnchor={anchor}
        lineHeight={LINE_HEIGHT.normal}
      />
    </g>
  );
};

/**
 * 数学公式组件（DSL type: `formula`，Unicode 数学符号文本）。
 * 公式不自动换行（拆断比溢出更糟），超宽时按比例缩小字号，最小缩到 55%。
 */
export const Formula: ElementComponent<"formula"> = ({ element, state }) => {
  const { props } = element;
  const baseSize = props.fontSize ?? TYPE.title;
  const text = state.text ?? props.text;
  const lines = text.split("\n");
  const fontSize = fitFontSize(text, props.width, baseSize, 0.55, props.fontWeight, MATH_FONT);
  const { x, anchor } = alignProps(props.align, props.width);
  const lineHeight = fontSize * 1.25;
  const blockHeight = lines.length * lineHeight;
  const baseline = firstBaseline(props.valign, props.height, blockHeight, fontSize);

  return (
    <text x={x} y={baseline} fontSize={fontSize} fill={props.color ?? "#E5E7EB"} fontFamily={MATH_FONT} fontWeight={props.fontWeight ?? "medium"} textAnchor={anchor}>
      {lines.map((line, i) => (
        <tspan key={i} x={x} dy={i === 0 ? 0 : lineHeight}>
          {line}
        </tspan>
      ))}
    </text>
  );
};
