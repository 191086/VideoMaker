/**
 * 撤销 / 重做的状态转换（PRD §5.6.5），纯函数，不依赖 React。
 *
 * - past[i] 是第 i+1 步操作之前的状态，labels[i] 是第 i+1 步操作的说明；
 * - future / futureLabels 是已撤销的状态与被撤销操作的说明，最近的在前；
 * - present 是当前位置的状态：已执行前 past.length 步。
 */

export interface HistoryState<T> {
  past: T[];
  labels: string[];
  present: T;
  future: T[];
  futureLabels: string[];
}

/** 操作历史里的一条：第 index 步操作（从 1 起）。done 为 false 表示它已被撤销，可以重做。 */
export interface HistoryEntry {
  index: number;
  label: string;
  done: boolean;
}

/**
 * 撤销 / 重做 / 跳转之后的那次保存：后端据此给场景版本标注来源与说明
 * （「撤销：渲染片段」），而不是把它混进手动编辑里。
 */
export interface HistoryNavigation {
  action: "undo" | "redo" | "jump";
  /** 写进版本说明的文字：被撤销 / 重做的那步操作，或跳转到达的位置。 */
  label: string;
}

export const initialHistory = <T>(present: T): HistoryState<T> => ({
  past: [],
  labels: [],
  present,
  future: [],
  futureLabels: [],
});

/** 记一步操作：新状态入位，之前的撤销记录作废（重做分支被新的操作取代）。 */
export function applyHistoryStep<T>(state: HistoryState<T>, present: T, label: string, limit: number): HistoryState<T> {
  return {
    past: [...state.past.slice(-(limit - 1)), state.present],
    labels: [...state.labels.slice(-(limit - 1)), label],
    present,
    future: [],
    futureLabels: [],
  };
}

export function undoHistory<T>(state: HistoryState<T>): HistoryState<T> {
  if (state.past.length === 0) return state;
  return {
    past: state.past.slice(0, -1),
    labels: state.labels.slice(0, -1),
    present: state.past[state.past.length - 1],
    future: [state.present, ...state.future],
    futureLabels: [state.labels[state.labels.length - 1], ...state.futureLabels],
  };
}

export function redoHistory<T>(state: HistoryState<T>): HistoryState<T> {
  if (state.future.length === 0) return state;
  return {
    past: [...state.past, state.present],
    labels: [...state.labels, state.futureLabels[0]],
    present: state.future[0],
    future: state.future.slice(1),
    futureLabels: state.futureLabels.slice(1),
  };
}

/**
 * 跳到第 index 步操作之后的状态：0 表示回到最初，等于操作总数表示回到最新。
 * 回退时，被跳过的状态与操作说明进入 future；前进时重做已撤销的操作。
 */
export function jumpHistory<T>(state: HistoryState<T>, index: number): HistoryState<T> {
  const done = state.past.length;
  if (index === done) return state;
  if (index < done) {
    if (index < 0) return state;
    return {
      past: state.past.slice(0, index),
      labels: state.labels.slice(0, index),
      present: state.past[index],
      // 离当前位置由近到远：先是被跳过的各步之后的状态，最后是回退前的 present。
      future: [...state.past.slice(index + 1), state.present, ...state.future],
      futureLabels: [...state.labels.slice(index), ...state.futureLabels],
    };
  }
  const steps = Math.min(index - done, state.future.length);
  if (steps <= 0) return state;
  return {
    past: [...state.past, state.present, ...state.future.slice(0, steps - 1)],
    labels: [...state.labels, ...state.futureLabels.slice(0, steps)],
    present: state.future[steps - 1],
    future: state.future.slice(steps),
    futureLabels: state.futureLabels.slice(steps),
  };
}

/**
 * 从当前位置跳到第 index 步之后，这一下导航的说明（前提是 jumpHistory 确实会改变状态）。
 * 只回退 / 前进一步时等价于撤销 / 重做，说明里写那一步操作；跨多步则写到达的位置。
 */
export function describeHistoryJump<T>(state: HistoryState<T>, index: number): HistoryNavigation {
  const done = state.past.length;
  if (index === done - 1) return { action: "undo", label: state.labels[index] };
  if (index === done + 1) return { action: "redo", label: state.futureLabels[0] };
  if (index === 0) return { action: "jump", label: "回到最初状态" };
  return { action: "jump", label: `回到第 ${index} 步之后` };
}

/** 全部操作（旧的在前）与每一步是否仍然生效。 */
export function historyEntries<T>(state: HistoryState<T>): HistoryEntry[] {
  const offset = state.labels.length;
  return [
    ...state.labels.map((label, i) => ({ index: i + 1, label, done: true })),
    ...state.futureLabels.map((label, i) => ({ index: offset + i + 1, label, done: false })),
  ];
}
