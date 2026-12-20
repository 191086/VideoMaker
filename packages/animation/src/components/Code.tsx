import type { ElementComponent } from "../registry";
import { clamp01 } from "../timing";

interface CodePropsShape {
  width: number;
  height: number;
  code: string;
  /** 当前执行行（1-based；0 = 无高亮）。track 驱动它就是逐步执行的动画。 */
  line?: number;
  label?: string;
  fill?: string;
  color?: string;
}

/**
 * 代码执行过程组件（DSL type: `code`，PRD §5.3.6）：等宽字体逐行渲染 + 行号，
 * `line` 指向的行带执行高亮——由 track 驱动时就是代码逐行运行的动画；
 * 旁白对齐用 at:"word:…" 锚定，变量状态用旁边的 text 元素 + track 同帧驱动。
 * 行数超出容器高度时字号自动缩小（有 cellMin 下限），超过下限放不下的行由导出前检查提示。
 */
export const Code: ElementComponent<"code"> = ({ element, state, tokens }) => {
  const { props } = element;
  const p = props as CodePropsShape;
  const lines = p.code.replace(/\t/g, "    ").split("\n");
  const fontSize = Math.max(
    tokens.type.cellMin,
    Math.min(
      tokens.type.body,
      (p.height - tokens.space.md * 2) / Math.max(lines.length, 1) / tokens.lineHeight.normal,
    ),
  );
  const lineHeight = fontSize * tokens.lineHeight.normal;
  const gutterWidth = String(lines.length).length * fontSize * 0.62 + tokens.space.md * 1.5;
  const current = Math.round(p.line ?? 0);
  const currentRow = current >= 1 && current <= lines.length ? current : 0;
  const fontFamily = tokens.font.mono;
  const drawOpacity = 0.35 + clamp01(state.draw) * 0.65;

  return (
    <g opacity={drawOpacity}>
      {p.fill ? (
        <rect x={0} y={0} width={p.width} height={p.height} rx={tokens.radius.box} fill={p.fill} />
      ) : null}
      {/* 执行高亮行：整行横条铺满内容区（画在文字下方）。 */}
      {currentRow > 0 ? (
        <rect
          x={0}
          y={(currentRow - 1) * lineHeight}
          width={p.width}
          height={lineHeight}
          fill={tokens.color.accent}
          opacity={0.16}
        />
      ) : null}
      {lines.map((text, index) => {
        const row = index + 1;
        // 还没执行到的行淡一些：视觉焦点跟着 line 走。
        const dimmed = currentRow > 0 && row > currentRow;
        return (
          <g key={row}>
            <text
              x={gutterWidth - tokens.space.md}
              y={index * lineHeight + fontSize}
              fontSize={fontSize * 0.85}
              fill={tokens.color.dim}
              fontFamily={fontFamily}
              textAnchor="end"
              opacity={dimmed ? 0.4 : 0.9}
            >
              {row}
            </text>
            <text
              x={gutterWidth}
              y={index * lineHeight + fontSize}
              fontSize={fontSize}
              fill={p.color ?? tokens.color.text}
              fontFamily={fontFamily}
              opacity={dimmed ? 0.45 : 1}
            >
              {text || " "}
            </text>
          </g>
        );
      })}
      {p.label ? (
        <text
          x={0}
          y={-tokens.space.labelMd}
          fontSize={tokens.type.body}
          fill={tokens.color.label}
          fontFamily={tokens.font.sans}
        >
          {p.label}
        </text>
      ) : null}
    </g>
  );
};
