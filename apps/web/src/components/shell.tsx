"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { cn } from "@/lib/utils";
import { Icon } from "./icon";

const NAV_ITEMS = [
  { name: "工作台", icon: "grid", href: "/" },
  { name: "全部项目", icon: "folder", href: "/projects" },
] as const;

/** 全局壳：左侧 220px 固定侧边栏（移动端折叠为顶栏），内容区由各页面自行填充。 */
export function Shell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const editorActive = /^\/projects\/[^/]+$/.test(pathname);

  return (
    <div className="min-h-screen lg:pl-[220px]">
      <aside className="relative flow-root border-b border-line bg-sidebar lg:fixed lg:inset-y-0 lg:left-0 lg:flex lg:w-[220px] lg:flex-col lg:border-r lg:border-b-0">
        <Link
          href="/"
          className="mx-5 mt-4 mb-4 flex min-h-11 items-center gap-2.5 rounded-lg text-left lg:mt-5 lg:mb-8"
        >
          <span className="grid size-9 place-items-center rounded-[9px] bg-accent text-[#1b240e]">
            <Icon name="logo" size={24} />
          </span>
          <span className="font-display text-[23px] leading-none font-bold tracking-[-.055em]">VideoMaker</span>
        </Link>
        <div className="px-3 lg:px-4">
          <div className="mb-2 hidden px-3 text-sm font-medium text-muted lg:block">创作空间</div>
          <nav aria-label="主导航" className="flex flex-wrap gap-1 pb-3 lg:flex-col lg:pb-0">
            {NAV_ITEMS.map((item) => {
              const active = !editorActive && pathname === item.href;
              return (
                <Link
                  key={item.name}
                  href={item.href}
                  aria-current={active ? "page" : undefined}
                  className={cn(
                    "flex min-h-11 items-center gap-2.5 rounded-lg px-3 text-left text-sm font-medium",
                    active ? "bg-selected text-accent-ink" : "text-muted hover:bg-hover hover:text-ink",
                  )}
                >
                  <Icon name={item.icon} />
                  {item.name}
                  {active ? <span className="ml-auto hidden size-1.5 rounded-full bg-current lg:block" /> : null}
                </Link>
              );
            })}
          </nav>
        </div>
        <div className="lg:mx-4 lg:mt-auto lg:border-t lg:border-line lg:py-3">
          <div className="flex min-h-11 items-center gap-2 rounded-lg px-1 py-2 lg:p-2">
            <span className="grid size-9 shrink-0 place-items-center rounded-full border border-line bg-avatar font-display text-sm font-bold text-avatar-ink">
              VM
            </span>
            <span className="hidden min-w-0 text-left lg:block">
              <span className="block text-sm font-semibold">个人工作区</span>
              <span className="mt-0.5 block text-sm text-muted">{editorActive ? "编辑器" : "本地服务"}</span>
            </span>
          </div>
        </div>
      </aside>
      {children}
    </div>
  );
}
