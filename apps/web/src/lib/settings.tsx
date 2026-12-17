"use client";

import { createContext, useContext, useEffect, useMemo, useSyncExternalStore, type ReactNode } from "react";
import { SETTINGS_KEY, applyTheme, isTheme, type Theme } from "./theme";

export type { Theme };

/** 工作区设置：更改即时生效，仅保留在当前会话（sessionStorage），关闭标签页即重置。 */
export interface Settings {
  theme: Theme;
  provider: string;
  model: string;
  aspectRatio: string;
  targetDuration: string;
  safeArea: boolean;
  publishPlatform: string;
}

export const DEFAULT_SETTINGS: Settings = {
  theme: "dark",
  provider: "openai",
  model: "gpt-4.1",
  aspectRatio: "9:16",
  targetDuration: "60",
  safeArea: false,
  publishPlatform: "auto",
};

export const PROVIDERS = [{ value: "openai", label: "OpenAI" }];
export const MODELS: Record<string, { value: string; label: string }[]> = {
  openai: [{ value: "gpt-4.1", label: "GPT-4.1" }],
};
export const ASPECT_RATIOS = [
  { value: "9:16", label: "9:16 · 竖屏" },
  { value: "16:9", label: "16:9 · 横屏" },
  { value: "1:1", label: "1:1 · 方形" },
];
export const TARGET_DURATIONS = ["30", "60", "90", "120"].map((value) => ({ value, label: `${value} 秒` }));
export const PUBLISH_PLATFORMS = [
  { value: "auto", label: "按比例推荐" },
  { value: "douyin", label: "抖音" },
  { value: "bilibili", label: "哔哩哔哩" },
  { value: "wechat-channels", label: "微信视频号" },
  { value: "youtube-shorts", label: "YouTube Shorts" },
];

let cache: Settings | null = null;
const listeners = new Set<() => void>();

/** 首次读取时从会话存储加载，之后以内存缓存为准（getSnapshot 需返回稳定引用）。 */
function getSnapshot(): Settings {
  if (cache) return cache;
  let saved: Partial<Settings> | null = null;
  try {
    saved = JSON.parse(sessionStorage.getItem(SETTINGS_KEY) ?? "null");
  } catch {
    saved = null;
  }
  const theme = saved?.theme;
  cache = { ...DEFAULT_SETTINGS, ...saved, theme: isTheme(theme) ? theme : DEFAULT_SETTINGS.theme };
  return cache;
}

function getServerSnapshot(): Settings {
  return DEFAULT_SETTINGS;
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function commit(next: Settings) {
  cache = next;
  try {
    sessionStorage.setItem(SETTINGS_KEY, JSON.stringify(next));
  } catch {
    // 存储不可写（隐私模式等）时仅保留在内存中
  }
  for (const listener of listeners) listener();
}

interface SettingsContextValue {
  settings: Settings;
  setSetting: <K extends keyof Settings>(key: K, value: Settings[K]) => void;
  resetSettings: () => void;
}

const SettingsContext = createContext<SettingsContextValue | null>(null);

export function SettingsProvider({ children }: { children: ReactNode }) {
  const settings = useSyncExternalStore(subscribe, getSnapshot, getServerSnapshot);

  useEffect(() => applyTheme(settings.theme), [settings.theme]);

  const value = useMemo<SettingsContextValue>(
    () => ({
      settings,
      setSetting: (key, value) => commit({ ...settings, [key]: value }),
      resetSettings: () => commit(DEFAULT_SETTINGS),
    }),
    [settings],
  );

  return <SettingsContext.Provider value={value}>{children}</SettingsContext.Provider>;
}

export function useSettings(): SettingsContextValue {
  const ctx = useContext(SettingsContext);
  if (!ctx) throw new Error("useSettings 须在 SettingsProvider 内使用");
  return ctx;
}
