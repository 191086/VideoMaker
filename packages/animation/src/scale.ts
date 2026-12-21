/**
 * 图表的纯逻辑：数值轴的刻度工具（坐标系统与折线图共用）与折线图的范围 / 类目轴 / 图例排布。
 * 这个模块不依赖 React，也不做运行时的相对导入，node:test 可以直接加载。
 */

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

/** 步长自身的小数位数（2.5 → 1，0.25 → 2）：刻度值按它取整，浮点累加误差才不会露出来。 */
function decimalsOf(step: number): number {
  let decimals = 0;
  let scaled = step;
  // 步长只有 1 / 2 / 2.5 / 5 × 10ⁿ 几种，最多循环到 10⁻⁹ 量级。
  while (decimals < 10 && Math.abs(Math.round(scaled) - scaled) > 1e-9) {
    scaled *= 10;
    decimals += 1;
  }
  return decimals;
}

/** 在 [min, max] 内按 step 生成刻度值（修正到 step 的精度）。 */
export function tickValues(min: number, max: number, step: number): number[] {
  if (!(max > min) || !(step > 0)) return [min, max];
  const decimals = decimalsOf(step);
  const first = Math.ceil(min / step - 1e-9) * step;
  const values: number[] = [];
  for (let v = first; v <= max + step * 1e-6; v += step) {
    values.push(Number(v.toFixed(decimals)));
    if (values.length > 50) break;
  }
  return values;
}

/** 折线图 y 轴的范围与刻度。 */
export interface ValueRange {
  min: number;
  max: number;
  ticks: number[];
}

/**
 * 折线图的数值范围：显式给出的那一端原样使用；没给的一端向外取整到「整」刻度，
 * 并保证包含 0 与全部数据点（只有 yMax 时下限同样取到 0 或数据最小值）。
 */
export function lineChartRange(values: number[], yMin?: number, yMax?: number): ValueRange {
  const dataMin = Math.min(...values);
  const dataMax = Math.max(...values);
  const hasMin = typeof yMin === "number";
  const hasMax = typeof yMax === "number";
  let min = hasMin ? yMin : Math.min(0, dataMin);
  let max = hasMax ? yMax : Math.max(0, dataMax);
  // 全是同一个值（或显式范围退化）时给一个单位高度，避免除零。
  if (!(max > min)) max = min + (Math.abs(min) || 1);
  const step = niceStep(max - min, 4);
  if (!hasMin) min = Math.floor(min / step + 1e-9) * step;
  if (!hasMax) max = Math.ceil(max / step - 1e-9) * step;
  return { min, max, ticks: tickValues(min, max, niceStep(max - min, 4)) };
}

/** 类目 x 轴：count 个点在 [left, left + width] 内等距排开，首尾贴边；只有一个点时落在正中。 */
export function categoryXs(left: number, width: number, count: number): number[] {
  if (count <= 0) return [];
  if (count === 1) return [left + width / 2];
  const step = width / (count - 1);
  return Array.from({ length: count }, (_, index) => left + step * index);
}

/** 图例条目的落点：在 maxWidth 内从左到右排开，放不下就换到下一行。 */
export function layoutLegend(widths: number[], gap: number, maxWidth: number): Array<{ x: number; row: number }> {
  const placed: Array<{ x: number; row: number }> = [];
  let row = 0;
  // 游标停在上一条的右端；换行后回到行首（第一项减去 gap 后正好是 0）。
  let cursor = -gap;
  widths.forEach((width, index) => {
    if (index > 0 && cursor + gap + width > maxWidth) {
      row += 1;
      cursor = -gap;
    }
    const x = cursor + gap;
    placed.push({ x, row });
    cursor = x + width;
  });
  return placed;
}
