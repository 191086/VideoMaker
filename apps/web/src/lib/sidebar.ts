import { useSyncExternalStore } from "react";

const COLLAPSED_KEY = "videomaker.sidebar-collapsed";
const WIDTH_KEY = "videomaker.sidebar-width";

/** 折叠态图标栏宽度；展开态默认宽度与可拖范围（px）。 */
export const SIDEBAR_RAIL_WIDTH = 56;
/** 默认宽度需容下品牌名 + 折叠按钮（约 228px），再窄品牌名才会截断。 */
export const SIDEBAR_DEFAULT_WIDTH = 240;
export const SIDEBAR_MIN_WIDTH = 192;
export const SIDEBAR_MAX_WIDTH = 400;

interface SidebarPrefs {
  collapsed: boolean;
  /** 展开态自定义宽度；null = 从未拖过，用默认宽。 */
  width: number | null;
}

/** 服务端快照：默认折叠，水合期间与客户端首帧一致，之后才读真实偏好。 */
const SERVER_PREFS: SidebarPrefs = { collapsed: true, width: null };

let snapshot: SidebarPrefs | null = null;
const listeners = new Set<() => void>();

function read(): SidebarPrefs {
  try {
    const collapsed = localStorage.getItem(COLLAPSED_KEY);
    const rawWidth = localStorage.getItem(WIDTH_KEY);
    const width = rawWidth === null ? NaN : Number(rawWidth);
    return { collapsed: collapsed !== "0", width: Number.isFinite(width) ? Math.round(width) : null };
  } catch {
    return SERVER_PREFS;
  }
}

// getSnapshot 必须返回稳定引用：首次读取后缓存，之后的变更只经 commit。
function getSnapshot(): SidebarPrefs {
  if (!snapshot) snapshot = read();
  return snapshot;
}

function getServerSnapshot(): SidebarPrefs {
  return SERVER_PREFS;
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  // storage 事件只在其他 tab 写入时触发，同 tab 的变更已在 commit 内通知。
  const onStorage = () => {
    const next = read();
    if (next.collapsed !== snapshot?.collapsed || next.width !== snapshot?.width) {
      snapshot = next;
      for (const fn of listeners) fn();
    }
  };
  window.addEventListener("storage", onStorage);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", onStorage);
  };
}

function commit(next: SidebarPrefs) {
  snapshot = next;
  for (const fn of listeners) fn();
}

export function useSidebarPrefs(): SidebarPrefs {
  return useSyncExternalStore(subscribe, getSnapshot, getServerSnapshot);
}

export function setSidebarCollapsed(collapsed: boolean) {
  try {
    localStorage.setItem(COLLAPSED_KEY, collapsed ? "1" : "0");
  } catch {
    // 不可写则仅本次会话生效
  }
  commit({ ...getSnapshot(), collapsed });
}

export function clampSidebarWidth(width: number): number {
  return Math.min(SIDEBAR_MAX_WIDTH, Math.max(SIDEBAR_MIN_WIDTH, Math.round(width)));
}

/** persist=false 用于拖拽中只更新内存，松手再落库。 */
export function setSidebarWidth(width: number | null, persist = true) {
  if (persist) {
    try {
      if (width === null) localStorage.removeItem(WIDTH_KEY);
      else localStorage.setItem(WIDTH_KEY, String(width));
    } catch {
      // 不可写则仅本次会话生效
    }
  }
  commit({ ...getSnapshot(), width });
}
