import { useLayoutEffect, useMemo, useRef, useState } from "react";
import type { DesignTokens } from "../tokens";
import { renderLatex } from "../formula";

type Align = "left" | "center" | "right";
type Valign = "top" | "middle" | "bottom";

interface NaturalSize {
  width: number;
  height: number;
}

/**
 * LaTeX 公式（KaTeX 排版）。
 *
 * KaTeX 输出的是 HTML，放在 SVG foreignObject 里；画布预览与 Remotion 成片走同一个组件。
 * 与纯文本公式一致：不换行，超宽时整体等比缩小，缩放后的盒子按 align / valign 在元素框内对齐。
 *
 * 结构分两层：内容层始终保持自然尺寸（width: max-content），缩放只通过 transform 施加；
 * 外层盒子的尺寸 = 自然尺寸 × 缩放比。测量永远量内容层（offsetWidth 是 transform 之前的布局尺寸），
 * 所以重复测量是幂等的——字体就绪后重测不会把已缩放的盒子误当成自然尺寸。
 * 相同输入恒得相同结果，满足组件契约（time 的纯函数、确定性）。
 */
export function LatexFormula({
  text,
  fontSize,
  width,
  height,
  color,
  align,
  valign,
  tokens,
}: {
  text: string;
  fontSize: number;
  width: number;
  height: number;
  color: string;
  align: Align | undefined;
  valign: Valign | undefined;
  tokens: DesignTokens;
}) {
  const { blocks } = useMemo(() => renderLatex(text), [text]);
  const content = useRef<HTMLDivElement | null>(null);
  const [size, setSize] = useState<NaturalSize | null>(null);

  useLayoutEffect(() => {
    const node = content.current;
    if (!node) return;
    const measure = () => setSize({ width: node.offsetWidth, height: node.offsetHeight });
    measure();
    // KaTeX 字体加载前后文字宽度不同，缩放比例必须按最终字体计算：字体就绪后再测一次。
    if (typeof document !== "undefined" && "fonts" in document) {
      document.fonts.ready.then(measure).catch(() => undefined);
    }
  }, [blocks, fontSize]);

  const scale = size
    ? Math.min(1, width / Math.max(size.width, 1), (height * 1.6) / Math.max(size.height, 1))
    : 1;
  const justifyContent = align === "center" ? "center" : align === "right" ? "flex-end" : "flex-start";
  const alignItems = valign === "middle" ? "center" : valign === "bottom" ? "flex-end" : "flex-start";
  const lineHeight = tokens.lineHeight.formula;

  return (
    <foreignObject x={0} y={0} width={width} height={height} style={{ overflow: "visible" }}>
      <div
        style={{
          display: "flex",
          width,
          height,
          color,
          fontSize,
          lineHeight,
          justifyContent,
          alignItems,
        }}
      >
        {/* 缩放后的盒子：尺寸恒等于自然尺寸 × 缩放比，对齐基于它。 */}
        <div
          style={{
            flexShrink: 0,
            overflow: "visible",
            ...(size ? { width: size.width * scale, height: size.height * scale } : undefined),
          }}
        >
          {/* 内容层：始终按自然尺寸排版，缩放只靠 transform。 */}
          <div
            ref={content}
            style={{
              width: "max-content",
              // 公式不折行（拆断比缩小更糟）。
              whiteSpace: "nowrap",
              ...(scale !== 1 ? { transform: `scale(${scale})`, transformOrigin: "top left" } : undefined),
            }}
          >
            {blocks.map((html, index) =>
              html ? (
                <div key={index} dangerouslySetInnerHTML={{ __html: html }} />
              ) : (
                // 空行占位，保持多行公式的行距与纯文本路径一致。
                <div key={index} style={{ height: fontSize * lineHeight }} />
              ),
            )}
          </div>
        </div>
      </div>
    </foreignObject>
  );
}
