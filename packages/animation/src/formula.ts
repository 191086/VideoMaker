import type { FormulaFormat, Scene } from "@videomaker/scene-dsl";
import katex from "katex";

/**
 * 公式排版（PRD 第一阶段：出版级公式排版）。
 *
 * LaTeX 源码经 KaTeX 排版成 HTML，放在 SVG foreignObject 里；Unicode 数学符号文本
 * 仍走纯文本路径。格式识别是纯函数，TS 与 Python 两侧（apps/api/app/core/formula.py）
 * 使用同一条规则，保证 LLM 输出在两侧得到一致的解释。
 */

/** 含 LaTeX 命令或只有 LaTeX 才有的语法特征时按 LaTeX 渲染。 */
const LATEX_PATTERN = /\\[a-zA-Z]+|\$|&|_\{|[\^]/;

export function detectFormulaFormat(text: string): FormulaFormat {
  return LATEX_PATTERN.test(text) ? "latex" : "unicode";
}

/** 显式 format 优先；否则按内容识别。 */
export function resolveFormulaFormat(props: { text?: string; format?: FormulaFormat }): FormulaFormat {
  if (props.format) return props.format;
  return detectFormulaFormat(props.text ?? "");
}

export interface LatexRender {
  /** 每行一个 KaTeX HTML 片段（text 以换行分行的各个公式）。 */
  blocks: string[];
  /** KaTeX 解析错误信息；没有错误时为 null。 */
  error: string | null;
}

/** 渲染 LaTeX 文本。任一行解析失败时整体报错（渲染端回退到纯文本，不输出残缺公式）。 */
export function renderLatex(text: string): LatexRender {
  const blocks: string[] = [];
  // KaTeX 直接吃 LaTeX 源码；LLM 习惯的 $...$ / $$...$$ 包裹（以及行内的数学定界符）在渲染前剥掉。
  const source = text.replace(/\$\$?/g, "");
  for (const line of source.split("\n")) {
    if (!line.trim()) {
      blocks.push("");
      continue;
    }
    try {
      blocks.push(
        katex.renderToString(line, {
          displayMode: false,
          throwOnError: true,
          strict: "ignore",
          output: "html",
        }),
      );
    } catch (error) {
      return { blocks: [], error: error instanceof Error ? error.message : String(error) };
    }
  }
  return { blocks, error: null };
}

/** 公式的 KaTeX 解析错误；可渲染时返回 null。供导出前检查使用。 */
export function latexError(text: string): string | null {
  return renderLatex(text).error;
}

/**
 * LaTeX 源码对应的可见文本（去掉命令名、分组括号等排版记号），用于布局 lint 估算公式宽度。
 * KaTeX 的真实宽度要排版后才知道，这里只做保守估算。
 */
export function latexPlainText(text: string): string {
  return text
    .replace(/\\(?:begin|end)\s*\{[^{}]*\}/g, "")
    .replace(/\\[a-zA-Z]+/g, "")
    .replace(/\\[,;:! ]/g, "")
    .replace(/[{}&$^]/g, "");
}

/** KaTeX 自带的字体族：渲染前需要等它们加载完成，否则成片会截到回退字体。 */
export const KATEX_FONT_FAMILIES = [
  "KaTeX_AMS",
  "KaTeX_Caligraphic",
  "KaTeX_Fraktur",
  "KaTeX_Main",
  "KaTeX_Math",
  "KaTeX_SansSerif",
  "KaTeX_Script",
  "KaTeX_Size1",
  "KaTeX_Size2",
  "KaTeX_Size3",
  "KaTeX_Size4",
  "KaTeX_Typewriter",
] as const;

/** 场景里是否有需要 KaTeX 排版的公式。 */
export function sceneUsesLatex(scene: Pick<Scene, "elements">): boolean {
  return scene.elements.some(
    (element) => element.type === "formula" && resolveFormulaFormat(element.props) === "latex",
  );
}

/**
 * 等待 KaTeX 字体就绪。宿主（web 预览、Remotion 合成）在渲染前调用，
 * 保证预览与成片用的是同一套字体，而不是系统回退字体。
 */
export async function loadLatexFonts(): Promise<void> {
  if (typeof document === "undefined" || !("fonts" in document)) return;
  await Promise.all(KATEX_FONT_FAMILIES.map((family) => document.fonts.load(`16px ${family}`)));
}
