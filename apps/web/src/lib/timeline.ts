/**
 * 多轨时间轴的纯逻辑（不依赖 React 与 workspace 包，便于 node:test 直接跑）：
 * 时间刻度、时间 ↔ 位置的换算、动画条的分行、旁白词级时间戳的合并。
 */

export interface Span {
  start: number;
  end: number;
}

/**
 * 时间刻度的间隔（秒）：1 / 2 / 5 / 10 × 10ⁿ，让相邻两个刻度在轨道上至少隔 minPx 像素。
 */
export function tickStep(duration: number, lanesWidth: number, minPx = 72): number {
  if (!(duration > 0) || !(lanesWidth > 0)) return 1;
  const raw = (duration * minPx) / lanesWidth;
  const magnitude = 10 ** Math.floor(Math.log10(raw));
  const normalized = raw / magnitude;
  const nice = normalized <= 1 ? 1 : normalized <= 2 ? 2 : normalized <= 5 ? 5 : 10;
  return nice * magnitude;
}

/** 刻度的时间：从 0 到时长（含），间隔均匀，最多 201 个。 */
export function tickTimes(duration: number, step: number): number[] {
  if (!(duration > 0) || !(step > 0)) return [];
  const times: number[] = [];
  for (let index = 0; index <= 200; index += 1) {
    const time = Number((index * step).toPrecision(12));
    if (time > duration + 1e-9) break;
    times.push(time);
  }
  return times;
}

/** 刻度标签：不满一分钟时整数不带小数、其余最多两位；满一分钟用 m:ss。 */
export function formatTick(time: number): string {
  if (time < 60) return Number.isInteger(time) ? String(time) : String(Math.round(time * 100) / 100);
  const minutes = Math.floor(time / 60);
  const seconds = time - minutes * 60;
  return `${minutes}:${seconds < 10 ? "0" : ""}${formatTick(seconds)}`;
}

/** 时间 → 轨道上的百分比位置。 */
export function timeToPercent(time: number, duration: number): number {
  if (!(duration > 0)) return 0;
  return (time / duration) * 100;
}

/** 轨道上的位置（0~1）→ 时间，夹在 [0, duration]。 */
export function positionToTime(ratio: number, duration: number): number {
  if (!(duration > 0)) return 0;
  return Math.min(duration, Math.max(0, ratio * duration));
}

/**
 * 把有时间区间的条排进行里：按开始时间排序，每一条放进第一条「已经结束」的行（首尾相接算不重叠），
 * 行数最少；返回的每一行内部按时间有序。
 */
export function packRows<T extends Span>(items: readonly T[]): T[][] {
  const sorted = [...items].sort((a, b) => a.start - b.start || a.end - b.end);
  const rows: T[][] = [];
  const rowEnds: number[] = [];
  for (const item of sorted) {
    const index = rowEnds.findIndex((end) => item.start >= end - 1e-6);
    if (index < 0) {
      rows.push([item]);
      rowEnds.push(item.end);
    } else {
      rows[index]!.push(item);
      rowEnds[index] = Math.max(rowEnds[index]!, item.end);
    }
  }
  return rows;
}

/**
 * 把词级时间戳并成一行里尽量少的段：相邻两词的间隙不超过 gap 秒就合成一段。
 * 中文之间直接相连，两侧是字母数字时补一个空格。输入不被修改。
 */
export function groupCues<T extends Span & { text: string }>(cues: readonly T[], gap = 0.35): Array<Span & { text: string }> {
  const groups: Array<Span & { text: string }> = [];
  for (const cue of cues) {
    const last = groups[groups.length - 1];
    if (last && cue.start - last.end <= gap) {
      const spacer = /[A-Za-z0-9]$/.test(last.text) && /^[A-Za-z0-9]/.test(cue.text) ? " " : "";
      last.text += spacer + cue.text;
      last.end = Math.max(last.end, cue.end);
    } else {
      groups.push({ start: cue.start, end: cue.end, text: cue.text });
    }
  }
  return groups;
}
