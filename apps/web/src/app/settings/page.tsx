"use client";

import { Icon } from "@/components/icon";
import { AppearanceSection, ExportSection, ModelSection, NewProjectSection, PreviewSection } from "@/components/settings-sections";
import { Shell, SidebarMenuButton } from "@/components/shell";
import { Button } from "@/components/ui";
import { useSettings } from "@/lib/settings";

export default function SettingsPage() {
  const { resetSettings } = useSettings();
  return (
    <Shell>
      <header className="flex min-h-[65px] items-center border-b border-line px-4 sm:px-7 xl:px-9">
        <div className="flex items-center gap-2 text-sm font-semibold">
          <SidebarMenuButton />
          <Icon name="settings" />
          <span>设置</span>
        </div>
      </header>

      <main className="mx-auto w-full max-w-[1000px] px-4 py-8 sm:px-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h1 className="text-[28px] leading-tight font-bold tracking-tight">工作区设置</h1>
            <p className="mt-2 text-sm text-muted">管理外观、AI 模型和创作默认选项。更改即时生效，仅保留在当前会话中。</p>
          </div>
          <Button variant="secondary" onClick={resetSettings}>
            恢复默认设置
          </Button>
        </div>

        <div className="mt-4 flex flex-col gap-4">
          <AppearanceSection />
          <ModelSection />
          <NewProjectSection />
          <PreviewSection />
          <ExportSection />
        </div>
      </main>
    </Shell>
  );
}
