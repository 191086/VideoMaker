import type { ElementComponent } from "../registry";
import { MultilineText, fitFontSize, splitLines } from "../draw";
import { latexError, resolveFormulaFormat } from "../formula";
import { LatexFormula } from "./LatexFormula";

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
export const TextBox: ElementComponent<"text"> = ({ element, state, tokens }) => {
  const { props } = element;
  const fontSize = props.fontSize ?? tokens.type.subtitle;
  const { x, anchor } = alignProps(props.align, props.width);
  const text = state.text ?? props.text;
  const lines = splitLines(text, props.width, fontSize, props.fontWeight, tokens.font.sans);
  const lineHeight = fontSize * tokens.lineHeight.normal;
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
          rx={props.radius ?? tokens.radius.chip}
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
        fill={props.color ?? tokens.color.text}
        fontFamily={tokens.font.sans}
        fontWeight={props.fontWeight ?? tokens.weight.regular}
        textAnchor={anchor}
        lineHeight={tokens.lineHeight.normal}
      />
    </g>
  );
};

/** 公式超宽时最多缩小的比例：再小在手机上就读不清了。 */
const FORMULA_MIN_SCALE = 0.55;

/**
 * 数学公式组件（DSL type: `formula`）。
 * LaTeX 源码交给 KaTeX 排版（LatexFormula）；Unicode 数学符号文本走纯文本路径。
 * 公式不自动换行（拆断比溢出更糟），超宽时按比例缩小字号，最小缩到 55%。
 */
export const Formula: ElementComponent<"formula"> = ({ element, state, tokens }) => {
  const { props } = element;
  const text = state.text ?? props.text;
  // KaTeX 解析失败时回退到纯文本路径，保证原文可见而不是空白或残缺的公式。
  if (resolveFormulaFormat(props) === "latex" && !latexError(text)) {
    return (
      <LatexFormula
        text={text}
        fontSize={props.fontSize ?? tokens.type.title}
        width={props.width}
        height={props.height}
        color={props.color ?? tokens.color.soft}
        align={props.align}
        valign={props.valign}
        tokens={tokens}
      />
    );
  }
  const baseSize = props.fontSize ?? tokens.type.title;
  const lines = text.split("\n");
  const fontSize = fitFontSize(text, props.width, baseSize, FORMULA_MIN_SCALE, props.fontWeight, tokens.font.math);
  const { x, anchor } = alignProps(props.align, props.width);
  const lineHeight = fontSize * tokens.lineHeight.formula;
  const blockHeight = lines.length * lineHeight;
  const baseline = firstBaseline(props.valign, props.height, blockHeight, fontSize);

  return (
    <text x={x} y={baseline} fontSize={fontSize} fill={props.color ?? tokens.color.soft} fontFamily={tokens.font.math} fontWeight={props.fontWeight ?? tokens.weight.medium} textAnchor={anchor}>
      {lines.map((line, i) => (
        <tspan key={i} x={x} dy={i === 0 ? 0 : lineHeight}>
          {line}
        </tspan>
      ))}
    </text>
  );
};
