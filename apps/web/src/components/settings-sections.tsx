"use client";

import type { ReactNode } from "react";
import { ASPECT_RATIOS, MODELS, PUBLISH_PLATFORMS, PROVIDERS, TARGET_DURATIONS, useSettings, type Theme } from "@/lib/settings";
import { SAFE_AREA_PRESETS } from "@/lib/safe-areas";
import { Icon } from "./icon";
import { Input, Segmented, Select, Switch } from "./ui";

/** 设置分区卡片：图标 + 标题的卡头，下方为分隔线隔开的设置行。 */
function SettingsSection({ icon, title, children }: { icon: string; title: string; children: ReactNode }) {
  return (
    <section className="overflow-hidden rounded-xl border border-line bg-panel">
      <h2 className="flex items-center gap-2.5 border-b border-line px-5 py-3 text-base font-semibold">
        <span className="grid size-8 place-items-center rounded-lg bg-selected text-accent-ink">
          <Icon name={icon} />
        </span>
        {title}
      </h2>
      <div className="divide-y divide-line">{children}</div>
    </section>
  );
}

/** 设置行：左侧标题 + 说明，右侧定宽控件（窄屏时上下堆叠）。 */
function SettingsRow({ title, description, children }: { title: string; description: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-3 px-5 py-4 sm:flex-row sm:items-center sm:justify-between">
      <div className="min-w-0">
        <h3 className="text-[15px] font-semibold">{title}</h3>
        <p className="mt-1 text-sm leading-5 text-muted">{description}</p>
      </div>
      <div className="w-full shrink-0 sm:w-44">{children}</div>
    </div>
  );
}

const THEME_OPTIONS: { value: Theme; label: string; icon: string }[] = [
  { value: "light", label: "浅色模式", icon: "sun" },
  { value: "dark", label: "深色模式", icon: "moon" },
  { value: "system", label: "跟随系统", icon: "monitor" },
];

export function AppearanceSection() {
  const { settings, setSetting } = useSettings();
  return (
    <SettingsSection icon="sun" title="外观">
      <div className="px-5 py-4">
        <Segmented name="theme" value={settings.theme} options={THEME_OPTIONS} onChange={(theme) => setSetting("theme", theme)} className="sm:grid-cols-3" />
      </div>
    </SettingsSection>
  );
}

export function ModelSection() {
  const { settings, setSetting } = useSettings();
  const models = MODELS[settings.provider] ?? [];
  return (
    <SettingsSection icon="sparkle" title="AI 模型">
      <SettingsRow title="模型供应商" description="展示配置：切换后模型列表随之更新；实际调用由服务端配置决定。">
        <Select
          aria-label="模型供应商"
          value={settings.provider}
          onChange={(e) => {
            const provider = e.target.value;
            setSetting("provider", provider);
            setSetting("model", MODELS[provider]?.[0]?.value ?? "");
          }}
        >
          {PROVIDERS.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </Select>
      </SettingsRow>
      <SettingsRow title="默认模型" description="仅预填新建项目界面的展示配置；实际使用的模型由服务端统一配置（本区选择不会改变后端行为）。">
        <Select aria-label="默认模型" value={settings.model} onChange={(e) => setSetting("model", e.target.value)}>
          {models.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </Select>
      </SettingsRow>
    </SettingsSection>
  );
}

export function NewProjectSection() {
  const { settings, setSetting } = useSettings();
  return (
    <SettingsSection icon="panel" title="新建项目">
      <SettingsRow title="默认视频比例" description="用于新建项目，不改变已有视频的比例。">
        <Select aria-label="默认视频比例" value={settings.aspectRatio} onChange={(e) => setSetting("aspectRatio", e.target.value)}>
          {ASPECT_RATIOS.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </Select>
      </SettingsRow>
      <SettingsRow title="默认目标时长" description="预填新建项目的目标时长，创建时仍可调整。">
        <Select aria-label="默认目标时长" value={settings.targetDuration} onChange={(e) => setSetting("targetDuration", e.target.value)}>
          {TARGET_DURATIONS.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </Select>
      </SettingsRow>
    </SettingsSection>
  );
}

export function PreviewSection() {
  const { settings, setSetting } = useSettings();
  const custom = settings.safeAreaCustom;
  const setCustom = (field: "top" | "bottom" | "left" | "right", text: string) => {
    const value = Math.round(Math.max(0, Math.min(1, Number(text) || 0)) * 1000) / 1000;
    setSetting("safeAreaCustom", { ...custom, [field]: value });
  };
  return (
    <SettingsSection icon="grid" title="场景预览">
      <SettingsRow title="默认显示安全区" description="打开项目时显示参考线。参考线不会写入成片。">
        <Switch
          checked={settings.safeArea}
          onCheckedChange={(safeArea) => setSetting("safeArea", safeArea)}
          label={settings.safeArea ? "开启" : "关闭"}
          className="w-full"
        />
      </SettingsRow>
      <SettingsRow title="安全区预设" description="平台 UI 遮挡的参考范围（PRD §7.3）；也可以自定义四条边的比例。">
        <div className="w-full space-y-2">
          <Select
            aria-label="安全区预设"
            value={settings.safeAreaPreset}
            onChange={(e) => setSetting("safeAreaPreset", e.target.value as typeof settings.safeAreaPreset)}
          >
            {Object.values(SAFE_AREA_PRESETS).map((preset) => (
              <option key={preset.key} value={preset.key}>
                {preset.label} · {preset.hint}
              </option>
            ))}
          </Select>
          {settings.safeAreaPreset === "custom" ? (
            <div className="grid grid-cols-4 gap-2">
              {(["top", "bottom", "left", "right"] as const).map((field) => (
                <label key={field} className="block text-xs text-muted">
                  <span className="mb-1 block">
                    {{ top: "顶部", bottom: "底部", left: "左", right: "右" }[field]}（0~1）
                  </span>
                  <Input
                    type="number"
                    min={0}
                    max={1}
                    step={0.01}
                    aria-label={`自定义${{ top: "顶部", bottom: "底部", left: "左", right: "右" }[field]}比例`}
                    value={custom[field]}
                    onChange={(e) => setCustom(field, e.target.value)}
                  />
                </label>
              ))}
            </div>
          ) : null}
        </div>
      </SettingsRow>
    </SettingsSection>
  );
}

export function ExportSection() {
  const { settings, setSetting } = useSettings();
  return (
    <SettingsSection icon="upload" title="导出与发布">
      <SettingsRow title="默认发布平台" description="打开发布面板时预选平台，用于规格检查。">
        <Select aria-label="默认发布平台" value={settings.publishPlatform} onChange={(e) => setSetting("publishPlatform", e.target.value)}>
          {PUBLISH_PLATFORMS.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </Select>
      </SettingsRow>
    </SettingsSection>
  );
}
