"use client";

import { useCallback, useEffect, useRef, useState } from "react";

export interface History<T> {
  present: T;
  /** 记入历史的更新（可撤销）。 */
  set: (next: T | ((prev: T) => T)) => void;
  /** 不记入历史的更新（如服务端回填）。 */
  replace: (next: T | ((prev: T) => T)) => void;
  reset: (next: T) => void;
  undo: () => void;
  redo: () => void;
  canUndo: boolean;
  canRedo: boolean;
}

interface State<T> {
  past: T[];
  present: T;
  future: T[];
}

/** 撤销 / 重做（PRD §5.6.5），纯内存历史，上限 limit 步。 */
export function useHistory<T>(initial: T, limit = 50): History<T> {
  const [state, setState] = useState<State<T>>({ past: [], present: initial, future: [] });

  const apply = useCallback((next: T | ((prev: T) => T), present: T) =>
    typeof next === "function" ? (next as (prev: T) => T)(present) : next, []);

  const set = useCallback(
    (next: T | ((prev: T) => T)) => {
      setState((s) => {
        const present = apply(next, s.present);
        if (Object.is(present, s.present)) return s;
        return { past: [...s.past.slice(-(limit - 1)), s.present], present, future: [] };
      });
    },
    [apply, limit],
  );

  const replace = useCallback(
    (next: T | ((prev: T) => T)) => {
      setState((s) => ({ ...s, present: apply(next, s.present) }));
    },
    [apply],
  );

  const reset = useCallback((next: T) => setState({ past: [], present: next, future: [] }), []);

  const undo = useCallback(() => {
    setState((s) => {
      if (s.past.length === 0) return s;
      const previous = s.past[s.past.length - 1];
      return { past: s.past.slice(0, -1), present: previous, future: [s.present, ...s.future] };
    });
  }, []);

  const redo = useCallback(() => {
    setState((s) => {
      if (s.future.length === 0) return s;
      const [next, ...rest] = s.future;
      return { past: [...s.past, s.present], present: next, future: rest };
    });
  }, []);

  return {
    present: state.present,
    set,
    replace,
    reset,
    undo,
    redo,
    canUndo: state.past.length > 0,
    canRedo: state.future.length > 0,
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
