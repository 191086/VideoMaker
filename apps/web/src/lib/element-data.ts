/**
 * 工作台里按文本编辑的结构化 props（不依赖 React 与 workspace 包，便于 node:test 直接跑）：
 * 折线图的 series 与类目标签、张量的形状标注。
 */

export interface SeriesData {
  name?: string;
  values: number[];
}

export type Parsed<T> = { value: T; error: null } | { value: undefined; error: string };

/**
 * 一行一条 series：「名称: 1, 2, 3」，名称可以省略，数值用逗号或空白分隔。
 * 错误信息带行号，直接显示在输入框下面；有一处不合法就整体不提交。
 */
export function parseSeries(text: string): Parsed<SeriesData[]> {
  const series: SeriesData[] = [];
  const lines = text.split("\n");
  for (const [index, raw] of lines.entries()) {
    const line = raw.trim();
    if (!line) continue;
    const separator = line.search(/[:：]/);
    const name = separator >= 0 ? line.slice(0, separator).trim() : "";
    const body = separator >= 0 ? line.slice(separator + 1) : line;
    const values: number[] = [];
    for (const token of body.split(/[,，;；\s]+/)) {
      if (!token) continue;
      const value = Number(token);
      if (!Number.isFinite(value)) return { value: undefined, error: `第 ${index + 1} 行的「${token}」不是数字` };
      values.push(value);
    }
    if (values.length < 2) return { value: undefined, error: `第 ${index + 1} 行至少要有 2 个数值` };
    series.push(name ? { name, values } : { values });
  }
  if (series.length === 0) return { value: undefined, error: "至少要有一条 series" };
  if (series.length > 6) return { value: undefined, error: "最多 6 条 series" };
  const count = series[0]!.values.length;
  if (series.some((item) => item.values.length !== count)) {
    return { value: undefined, error: "各条 series 的数值个数要一致（每行的数字一样多）" };
  }
  return { value: series, error: null };
}

export function formatSeries(series: readonly SeriesData[] | undefined): string {
  return (series ?? []).map((item) => `${item.name ? `${item.name}: ` : ""}${item.values.join(", ")}`).join("\n");
}

/** 类目标签：逗号或分号分隔，标签里的空格保留（如「epoch 1」）。 */
export function parseLabels(text: string): string[] {
  return text.split(/[,，;；]/).map((label) => label.trim()).filter(Boolean);
}

export function formatLabels(labels: readonly string[] | undefined): string {
  return (labels ?? []).join(", ");
}

/** 形状标注：「2, 3, 4」或「2×3×4」或「2 3 4」，每一维都必须是正整数，最多 4 维。 */
export function parseShape(text: string): Parsed<number[]> {
  const shape: number[] = [];
  for (const token of text.split(/[,，x×*\s]+/i)) {
    if (!token) continue;
    if (!/^\d+$/.test(token) || Number(token) < 1) return { value: undefined, error: `「${token}」不是正整数` };
    shape.push(Number(token));
  }
  if (shape.length > 4) return { value: undefined, error: "最多标注 4 维" };
  return { value: shape, error: null };
}

export function formatShape(shape: readonly number[] | undefined): string {
  return (shape ?? []).join(" × ");
}

/** 相对画面的比例（0~1）↔ 百分比输入框里的数：显示时保留一位小数，避免 0.335 变成 33.49999。 */
export function toPercent(ratio: number | undefined): number {
  return Math.round((ratio ?? 0) * 1000) / 10;
}

export function fromPercent(percent: number): number {
  return Math.min(1, Math.max(0, Math.round(percent * 10) / 1000));
}
