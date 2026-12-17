import type { ElementComponent } from "../registry";
import { MATH_FONT, SANS_FONT, measureEm, splitLines } from "../draw";

const alignProps = (align: "left" | "center" | "right" | undefined, width: number) =>
  align === "center"
    ? { x: width / 2, anchor: "middle" as const }
    : align === "right"
      ? { x: width, anchor: "end" as const }
      : { x: 0, anchor: "start" as const };

/** 文本 / 标题组件（DSL type: `text`），按宽度自动换行。 */
export const TextBox: ElementComponent<"text"> = ({ element, state }) => {
  const { props } = element;
  const fontSize = props.fontSize ?? 48;
  const { x, anchor } = alignProps(props.align, props.width);

  return (
    <text x={x} y={fontSize} fontSize={fontSize} fill={props.color ?? "#F9FAFB"} fontFamily={SANS_FONT} fontWeight={props.fontWeight ?? "normal"} textAnchor={anchor}>
      {splitLines(state.text ?? props.text, props.width, fontSize).map((line, i) => (
        <tspan key={i} x={x} dy={i === 0 ? 0 : fontSize * 1.3}>
          {line}
        </tspan>
      ))}
    </text>
  );
};

/**
 * 数学公式组件（DSL type: `formula`，Unicode 数学符号文本）。
 * 公式不自动换行（拆断比溢出更糟），超宽时按比例缩小字号，最小缩到 55%。
 */
export const Formula: ElementComponent<"formula"> = ({ element, state }) => {
  const { props } = element;
  const baseSize = props.fontSize ?? 56;
  const text = state.text ?? props.text;
  const lines = text.split("\n");
  const widest = Math.max(...lines.map((line) => measureEm(line) * baseSize), 1);
  const fontSize = Math.max(Math.round(baseSize * 0.55), Math.min(baseSize, Math.floor((props.width / widest) * baseSize)));
  const { x, anchor } = alignProps(props.align, props.width);

  return (
    <text x={x} y={fontSize} fontSize={fontSize} fill={props.color ?? "#E5E7EB"} fontFamily={MATH_FONT} fontWeight={props.fontWeight ?? "medium"} textAnchor={anchor}>
      {lines.map((line, i) => (
        <tspan key={i} x={x} dy={i === 0 ? 0 : fontSize * 1.25}>
          {line}
        </tspan>
      ))}
    </text>
  );
};
