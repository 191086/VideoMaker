"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  applyHistoryStep,
  describeHistoryJump,
  historyEntries,
  initialHistory,
  jumpHistory,
  type HistoryEntry,
  type HistoryNavigation,
  type HistoryState,
} from "./history-state";

export type { HistoryEntry, HistoryNavigation } from "./history-state";

export interface History<T> {
  present: T;
  /** 记入历史的更新（可撤销）；label 是这次操作的说明，显示在操作历史里。 */
  set: (next: T | ((prev: T) => T), label?: string) => void;
  /** 不记入历史的更新（如服务端回填）。 */
  replace: (next: T | ((prev: T) => T)) => void;
  reset: (next: T) => void;
  undo: () => void;
  redo: () => void;
  canUndo: boolean;
  canRedo: boolean;
  /** 本次会话的全部操作（旧的在前）与当前位置。 */
  entries: HistoryEntry[];
  /** 跳到第 index 步操作之后的状态；index 为 0 表示回到最初，等于操作总数表示回到最新。 */
  jumpTo: (index: number) => void;
  /** 最近一次撤销 / 重做 / 跳转的说明：随之后的保存一起提交，后端据此标注场景版本的来源。消费后请调用 clearNavigation。 */
  pendingNavigation: HistoryNavigation | null;
  clearNavigation: () => void;
}

interface Internal<T> {
  state: HistoryState<T>;
  navigation: HistoryNavigation | null;
}

/** 撤销 / 重做（PRD §5.6.5），纯内存历史，上限 limit 步；状态转换在 history-state.ts。 */
export function useHistory<T>(initial: T, limit = 50): History<T> {
  const [internal, setInternal] = useState<Internal<T>>(() => ({ state: initialHistory(initial), navigation: null }));
  const { state, navigation } = internal;

  const apply = useCallback(
    (next: T | ((prev: T) => T), present: T) => (typeof next === "function" ? (next as (prev: T) => T)(present) : next),
    [],
  );

  const set = useCallback(
    (next: T | ((prev: T) => T), label = "编辑") => {
      setInternal((current) => {
        const present = apply(next, current.state.present);
        if (Object.is(present, current.state.present)) return current;
        // 新的编辑取代了之前的导航：之后的保存就是普通的手动编辑。
        return { state: applyHistoryStep(current.state, present, label, limit), navigation: null };
      });
    },
    [apply, limit],
  );

  const replace = useCallback(
    (next: T | ((prev: T) => T)) => {
      setInternal((current) => ({ ...current, state: { ...current.state, present: apply(next, current.state.present) } }));
    },
    [apply],
  );

  const reset = useCallback((next: T) => setInternal({ state: initialHistory(next), navigation: null }), []);

  // 撤销 / 重做 / 跳转都是 jumpHistory 的特例；一并记下这一下导航的说明。
  const navigate = useCallback((to: (done: number) => number) => {
    setInternal((current) => {
      const index = to(current.state.past.length);
      const next = jumpHistory(current.state, index);
      if (next === current.state) return current;
      return { state: next, navigation: describeHistoryJump(current.state, index) };
    });
  }, []);
  const undo = useCallback(() => navigate((done) => done - 1), [navigate]);
  const redo = useCallback(() => navigate((done) => done + 1), [navigate]);
  const jumpTo = useCallback((index: number) => navigate(() => index), [navigate]);
  const clearNavigation = useCallback(
    () => setInternal((current) => (current.navigation === null ? current : { ...current, navigation: null })),
    [],
  );

  return {
    present: state.present,
    set,
    replace,
    reset,
    undo,
    redo,
    canUndo: state.past.length > 0,
    canRedo: state.future.length > 0,
    entries: historyEntries(state),
    jumpTo,
    pendingNavigation: navigation,
    clearNavigation,
  };
}

/** 分镜变更的防抖自动保存。 */
export function useAutosave(save: (shot: ShotLike) => Promise<unknown>, onError: (error: unknown) => void, delay = 700) {
  const timers = useRef(new Map<string, ReturnType<typeof setTimeout>>());
  const saveRef = useRef(save);
  const errorRef = useRef(onError);
  useEffect(() => {
    saveRef.current = save;
    errorRef.current = onError;
  }, [save, onError]);

  const schedule = useCallback(
    (shot: ShotLike) => {
      const existing = timers.current.get(shot.id);
      if (existing) clearTimeout(existing);
      timers.current.set(
        shot.id,
        setTimeout(() => {
          timers.current.delete(shot.id);
          saveRef.current(shot).catch((error: unknown) => errorRef.current(error));
        }, delay),
      );
    },
    [delay],
  );

  useEffect(() => {
    const pending = timers.current;
    return () => {
      pending.forEach((timer) => clearTimeout(timer));
      pending.clear();
    };
  }, []);

  return schedule;
}

interface ShotLike {
  id: string;
}

/** 全局快捷键：Ctrl/Cmd+Z 撤销，Ctrl/Cmd+Shift+Z 重做（焦点在输入框内时不拦截）。 */
export function useUndoShortcuts(undo: () => void, redo: () => void) {
  useEffect(() => {
    const handler = (event: KeyboardEvent) => {
      if (!(event.metaKey || event.ctrlKey)) return;
      const target = event.target as HTMLElement | null;
      const editing = target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.isContentEditable);
      if (editing) return;
      if (event.key.toLowerCase() === "z") {
        event.preventDefault();
        if (event.shiftKey) redo();
        else undo();
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [undo, redo]);
}
