/**
 * 场景元素列表的纯逻辑（不依赖 React 与 workspace 包，便于 node:test 直接跑）。
 */

export type LayerAction = "back" | "backward" | "forward" | "front";

export const LAYER_LABELS: Record<LayerAction, string> = {
  back: "置底",
  backward: "下移一层",
  forward: "上移一层",
  front: "置顶",
};

/** 元素还能不能往这个方向挪一层：已经贴边的操作不做（按钮据此禁用）。 */
export function canReorder(index: number, count: number, action: LayerAction): boolean {
  if (count < 2 || index < 0 || index >= count) return false;
  return action === "back" || action === "backward" ? index > 0 : index < count - 1;
}

/**
 * 调整叠放顺序：后画的元素盖在先画的上面。只挪被选中的那一个，其余元素的相对顺序不变。
 * 返回新数组；找不到元素或本来就贴边时返回内容相同的副本。
 */
export function reorderElement<T extends { id: string }>(elements: readonly T[], id: string, action: LayerAction): T[] {
  const from = elements.findIndex((element) => element.id === id);
  if (from < 0) return [...elements];
  let to = from;
  if (action === "front") to = elements.length - 1;
  else if (action === "back") to = 0;
  else if (action === "forward") to = Math.min(elements.length - 1, from + 1);
  else to = Math.max(0, from - 1);
  if (to === from) return [...elements];
  const next = [...elements];
  next.splice(from, 1);
  next.splice(to, 0, elements[from] as T);
  return next;
}
