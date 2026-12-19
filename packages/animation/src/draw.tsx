import type { ReactElement } from "react";

import { BASE_TOKENS } from "./theme";

/**
 * 与场景无关的默认字体 / 行高，供没有传入令牌的工具函数兜底。
 * 组件内请显式传入 tokens.font / tokens.lineHeight，这样令牌才能随场景预设生效。
 */
export const SANS_FONT = BASE_TOKENS.font.sans;
export const MATH_FONT = BASE_TOKENS.font.math;
export const DEFAULT_LINE_HEIGHT = BASE_TOKENS.lineHeight.normal;

const CJK = /[\u2e80-\u9fff\uf900-\ufaff\uff00-\uffef\u3000-\u303f]/;
const WIDE_SYMBOL = /[\u2190-\u21ff\u2200-\u22ff\u27f0-\u27ff]/;

/** Canvas 2D 上下文惰性创建：仅在浏览器 / Remotion 渲染环境可用，SSR 时回退到估算。 */
let measureCanvas: HTMLCanvasElement | null = null;
let measureContext: CanvasRenderingContext2D | null = null;
const measureCache = new Map<string, number>();

/**
 * 真实字体度量。
 *
 * 浏览器 / Remotion 的 headless Chrome 中用 canvas measureText 按实际字体栈测量；
 * SSR 与 Node 测试环境没有 document，回退到字符类型估算（measureEm）。
 * 结果按 (字号, 字重, 字体, 文本) 缓存，避免逐帧重复测量。
 */
export function measureTextWidth(
  text: string,
  fontSize: number,
  fontWeight: "normal" | "medium" | "bold" = "normal",
  fontFamily: string = SANS_FONT,
): number {
  if (typeof document === "undefined") return measureEm(text) * fontSize;
  if (!measureContext) {
    measureCanvas = document.createElement("canvas");
    measureContext = measureCanvas.getContext("2d");
  }
  if (!measureContext) return measureEm(text) * fontSize;

  const key = `${fontSize}|${fontWeight}|${fontFamily}|${text}`;
  const cached = measureCache.get(key);
  if (cached !== undefined) return cached;

  measureContext.font = `${fontWeight} ${fontSize}px ${fontFamily}`;
  const width = measureContext.measureText(text).width;
  measureCache.set(key, width);
  return width;
}

/** 粗略估算文本宽度（em 倍数）：CJK/全角约 1em，数学符号约 0.8em，其余约 0.55em。 */
export function measureEm(text: string): number {
  let em = 0;
  for (const ch of text) {
    if (ch === " ") em += 0.3;
    else if (CJK.test(ch)) em += 1;
    else if (WIDE_SYMBOL.test(ch)) em += 0.8;
    else em += 0.55;
  }
  return em;
}

/**
 * 按换行符与最大宽度切分文本（优先使用真实字体度量，失败时回退到估算）。
 * 公式类文本请勿调用：应保持单行并由组件自动缩小字号。
 */
export function splitLines(
  text: string,
  maxWidth: number,
  fontSize: number,
  fontWeight: "normal" | "medium" | "bold" = "normal",
  fontFamily: string = SANS_FONT,
): string[] {
  const lines: string[] = [];
  const widthOf = (value: string) => measureTextWidth(value, fontSize, fontWeight, fontFamily);
  for (const raw of text.split("\n")) {
    if (widthOf(raw) <= maxWidth) {
      lines.push(raw);
      continue;
    }
    let rest = raw;
    while (widthOf(rest) > maxWidth) {
      // 从最靠右的可断点（标点或空格）断行，找不到则按宽度硬切。
      let cut = -1;
      const chars = [...rest];
      let acc = "";
      for (let i = 0; i < chars.length; i++) {
        acc += chars[i];
        if (widthOf(acc) > maxWidth) {
          cut = i;
          break;
        }
      }
      if (cut <= 0) cut = chars.length;
      let breakAt = -1;
      for (let i = cut; i > Math.floor(cut * 0.5); i--) {
        if (/[，。！？；、,.!?;:\s]/.test(chars[i - 1])) {
          breakAt = i;
          break;
        }
      }
      const at = breakAt > 0 ? breakAt : cut;
      lines.push(chars.slice(0, at).join(""));
      rest = chars.slice(at).join("");
    }
    if (rest) lines.push(rest);
  }
  return lines;
}

interface MultilineTextProps {
  x: number;
  /** 首行基线 y。 */
  y: number;
  text: string;
  fontSize: number;
  /** 可用宽度（画布单位），超出则换行。 */
  maxWidth: number;
  fill: string;
  fontFamily: string;
  fontWeight?: "normal" | "medium" | "bold";
  textAnchor?: "start" | "middle" | "end";
  lineHeight?: number;
}

/** SVG 多行文本（tspan）。 */
export function MultilineText({
  x,
  y,
  text,
  fontSize,
  maxWidth,
  fill,
  fontFamily,
  fontWeight = "normal",
  textAnchor = "start",
  lineHeight = DEFAULT_LINE_HEIGHT,
}: MultilineTextProps): ReactElement {
  const lines = splitLines(text, maxWidth, fontSize, fontWeight, fontFamily);
  return (
    <text x={x} y={y} fontSize={fontSize} fill={fill} fontFamily={fontFamily} fontWeight={fontWeight} textAnchor={textAnchor}>
      {lines.map((line, i) => {
        const width = measureTextWidth(line, fontSize, fontWeight, fontFamily);
        // 实测仍超宽（例如超长英文单词）时，用 textLength 压缩字形，物理上保证不撑破容器。
        const clamp = width > maxWidth ? { textLength: maxWidth, lengthAdjust: "spacingAndGlyphs" as const } : {};
        return (
          <tspan key={i} x={x} dy={i === 0 ? 0 : fontSize * lineHeight} {...clamp}>
            {line}
          </tspan>
        );
      })}
    </text>
  );
}

/** 按最大宽度自适应字号（公式等不换行文本使用）。 */
export function fitFontSize(
  text: string,
  maxWidth: number,
  baseSize: number,
  minScale = 0.55,
  fontWeight: "normal" | "medium" | "bold" = "normal",
  fontFamily: string = SANS_FONT,
): number {
  const lines = text.split("\n");
  const widest = Math.max(...lines.map((line) => measureTextWidth(line, baseSize, fontWeight, fontFamily)), 1);
  if (widest <= maxWidth) return baseSize;
  return Math.max(Math.round(baseSize * minScale), Math.floor((maxWidth / widest) * baseSize));
}

/** 数字格式化：整数不带小数，否则最多两位。 */
export function formatNumber(value: number): string {
  if (!Number.isFinite(value)) return "—";
  if (Number.isInteger(value)) return String(value);
  return String(Math.round(value * 100) / 100);
}

/** 「整」刻度步长：1 / 2 / 2.5 / 5 × 10ⁿ，使刻度数接近 targetCount。 */
export function niceStep(range: number, targetCount: number): number {
  if (!(range > 0) || targetCount <= 0) return 1;
  const raw = range / targetCount;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const norm = raw / mag;
  const nice = norm <= 1 ? 1 : norm <= 2 ? 2 : norm <= 2.5 ? 2.5 : norm <= 5 ? 5 : 10;
  return nice * mag;
}

/** 在 [min, max] 内按 step 生成刻度值（浮点误差修正到 step 的小数位）。 */
export function tickValues(min: number, max: number, step: number): number[] {
  if (!(max > min) || !(step > 0)) return [min, max];
  const decimals = Math.max(0, -Math.floor(Math.log10(step)));
  const first = Math.ceil(min / step - 1e-9) * step;
  const values: number[] = [];
  for (let v = first; v <= max + step * 1e-6; v += step) {
    values.push(Number(v.toFixed(decimals)));
    if (values.length > 50) break;
  }
  return values;
}

/** Catmull-Rom 转三次贝塞尔，曲线经过所有给定点。 */
export function smoothPath(points: Array<[number, number]>): string {
  if (points.length < 2) return "";
  if (points.length === 2) return `M ${points[0][0]} ${points[0][1]} L ${points[1][0]} ${points[1][1]}`;
  let d = `M ${points[0][0]} ${points[0][1]}`;
  for (let i = 0; i < points.length - 1; i++) {
    const p0 = points[Math.max(i - 1, 0)];
    const p1 = points[i];
    const p2 = points[i + 1];
    const p3 = points[Math.min(i + 2, points.length - 1)];
    const c1x = p1[0] + (p2[0] - p0[0]) / 6;
    const c1y = p1[1] + (p2[1] - p0[1]) / 6;
    const c2x = p2[0] - (p3[0] - p1[0]) / 6;
    const c2y = p2[1] - (p3[1] - p1[1]) / 6;
    d += ` C ${c1x} ${c1y}, ${c2x} ${c2y}, ${p2[0]} ${p2[1]}`;
  }
  return d;
}

/** 矩形边框与「从中心 (cx,cy) 指向 (tx,ty)」射线的交点。 */
export function rectBorderPoint(
  cx: number,
  cy: number,
  width: number,
  height: number,
  tx: number,
  ty: number,
): [number, number] {
  const dx = tx - cx;
  const dy = ty - cy;
  if (dx === 0 && dy === 0) return [cx, cy];
  const tX = dx !== 0 ? width / 2 / Math.abs(dx) : Infinity;
  const tY = dy !== 0 ? height / 2 / Math.abs(dy) : Infinity;
  const t = Math.min(tX, tY);
  return [cx + dx * t, cy + dy * t];
}

/** 由数据范围到元素盒的线性映射。 */
export interface Scaler {
  sx: (x: number) => number;
  sy: (y: number) => number;
}

export function makeScaler(width: number, height: number, range: { xMin: number; xMax: number; yMin: number; yMax: number }): Scaler {
  const xMin = Math.min(range.xMin, range.xMax);
  const xMax = Math.max(range.xMin, range.xMax);
  const yMin = Math.min(range.yMin, range.yMax);
  const yMax = Math.max(range.yMin, range.yMax);
  const spanX = xMax - xMin || 1;
  const spanY = yMax - yMin || 1;
  return {
    sx: (x) => ((x - xMin) / spanX) * width,
    sy: (y) => height - ((y - yMin) / spanY) * height,
  };
}

/** 箭头头部的三角顶点（尖端在 (tipX,tipY)，方向角 angle 弧度）。 */
export function arrowHead(tipX: number, tipY: number, angle: number, length: number, width: number): string {
  const bx = tipX - Math.cos(angle) * length;
  const by = tipY - Math.sin(angle) * length;
  const px = Math.sin(angle) * width * 0.5;
  const py = -Math.cos(angle) * width * 0.5;
  return `${tipX},${tipY} ${bx + px},${by + py} ${bx - px},${by - py}`;
}
