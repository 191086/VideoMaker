"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { createContext, useContext, useEffect, useState, type CSSProperties, type PointerEvent, type ReactNode } from "react";
import { clampSidebarWidth, setSidebarCollapsed, setSidebarWidth, SIDEBAR_DEFAULT_WIDTH, SIDEBAR_RAIL_WIDTH, useSidebarPrefs } from "@/lib/sidebar";
import { cn } from "@/lib/utils";
import { Icon } from "./icon";
import { iconButton } from "./ui";

const NAV_ITEMS = [
  { name: "工作台", icon: "grid", href: "/" },
  { name: "全部项目", icon: "folder", href: "/projects" },
] as const;

type SidebarMode = "collapsed" | "expanded" | "drawer";

const SidebarContext = createContext<{ open: boolean; setOpen: (open: boolean) => void }>({ open: false, setOpen: () => {} });

/** <lg 顶栏的菜单按钮：打开侧边栏抽屉（lg+ 常驻侧栏，按钮隐藏）。 */
export function SidebarMenuButton() {
  const { setOpen } = useContext(SidebarContext);
  return (
    <button type="button" aria-label="打开导航" title="打开导航" onClick={() => setOpen(true)} className={cn(iconButton, "lg:hidden")}>
      <Icon name="menu" />
    </button>
  );
}

/**
 * 全局壳：lg+ 常驻侧栏（默认折叠为图标栏，可展开、拖宽，偏好记在 localStorage），
 * <lg 折叠为由顶栏菜单按钮打开的抽屉；内容区由各页面自行填充。
 */
export function Shell({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const { collapsed, width } = useSidebarPrefs();
  const sidebarWidth = collapsed ? SIDEBAR_RAIL_WIDTH : (width ?? SIDEBAR_DEFAULT_WIDTH);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  return (
    <SidebarContext.Provider value={{ open, setOpen }}>
      <div className="min-h-screen lg:pl-(--sidebar-w)" style={{ "--sidebar-w": `${sidebarWidth}px` } as CSSProperties}>
        <aside
          className={cn(
            "fixed inset-y-0 left-0 hidden flex-col border-r border-line bg-sidebar lg:flex",
            collapsed ? "w-14" : "w-(--sidebar-w)",
          )}
        >
          <SidebarContent mode={collapsed ? "collapsed" : "expanded"} />
          {collapsed ? null : <ResizeHandle />}
        </aside>
        {open ? (
          <div className="fixed inset-0 z-40 lg:hidden">
            <button type="button" aria-label="关闭导航" className="absolute inset-0 bg-black/25" onClick={() => setOpen(false)} />
            <aside className="absolute inset-y-0 left-0 w-[270px] max-w-[85vw] bg-sidebar shadow-xl">
              <SidebarContent mode="drawer" />
            </aside>
          </div>
        ) : null}
        {children}
      </div>
    </SidebarContext.Provider>
  );
}

function SidebarContent({ mode }: { mode: SidebarMode }) {
  const pathname = usePathname();
  const { setOpen } = useContext(SidebarContext);
  const editorActive = /^\/projects\/[^/]+$/.test(pathname);
  const settingsActive = pathname.startsWith("/settings");
  const labels = mode !== "collapsed";

  return (
    <div className={cn("flex h-full flex-col gap-6 overflow-hidden pb-5 pt-6", labels ? "px-4" : "items-center px-2.5")}>
      {/* 品牌：折叠态下应用图标即展开按钮（悬停换成展开图标）；抽屉内没有折叠开关。 */}
      {mode === "collapsed" ? (
        <button
          type="button"
          aria-label="展开侧栏"
          title="展开侧栏"
          onClick={() => setSidebarCollapsed(false)}
          className="group relative grid size-9 shrink-0 place-items-center rounded-[9px] bg-accent text-[#1b240e]"
        >
          <Icon name="logo" size={24} className="transition-opacity group-hover:opacity-0" />
          <Icon name="panel-open" size={18} className="absolute opacity-0 transition-opacity group-hover:opacity-100" />
        </button>
      ) : (
        <div className="flex items-center gap-1">
          <Link href="/" onClick={() => setOpen(false)} className="flex min-h-11 min-w-0 items-center gap-2.5 rounded-lg text-left">
            <span className="grid size-9 shrink-0 place-items-center rounded-[9px] bg-accent text-[#1b240e]">
              <Icon name="logo" size={24} />
            </span>
            <span className="truncate font-display text-[23px] leading-none font-bold tracking-[-.055em]">VideoMaker</span>
          </Link>
          {mode === "expanded" ? (
            <button type="button" aria-label="折叠侧栏" title="折叠侧栏" onClick={() => setSidebarCollapsed(true)} className={cn(iconButton, "ml-auto size-7 rounded-lg")}>
              <Icon name="panel-close" size={18} />
            </button>
          ) : null}
        </div>
      )}

      <nav aria-label="主导航" className={cn("flex flex-col gap-1", !labels && "items-center")}>
        {labels ? <div className="mb-2 px-3 text-sm font-medium text-muted">创作空间</div> : null}
        {NAV_ITEMS.map((item) => (
          <NavLink
            key={item.name}
            href={item.href}
            icon={item.icon}
            name={item.name}
            active={!editorActive && pathname === item.href}
            labels={labels}
            onNavigate={() => setOpen(false)}
          />
        ))}
      </nav>

      <nav aria-label="工作区" className={cn("mt-auto flex flex-col gap-1 border-t border-line pt-3", !labels && "items-center")}>
        <NavLink href="/settings" icon="settings" name="设置" active={settingsActive} labels={labels} onNavigate={() => setOpen(false)} />
      </nav>
    </div>
  );
}

/** 侧栏导航项：展开 / 抽屉态为图标 + 文字 + 选中圆点，折叠态只留居中图标并用 title 提示。 */
function NavLink({ href, icon, name, active, labels, onNavigate }: { href: string; icon: string; name: string; active: boolean; labels: boolean; onNavigate: () => void }) {
  return (
    <Link
      href={href}
      aria-current={active ? "page" : undefined}
      aria-label={name}
      title={labels ? undefined : name}
      onClick={onNavigate}
      className={cn(
        "flex items-center text-sm font-medium transition-colors",
        // 折叠态与「展开侧栏」按钮同规格：36×36 圆角方块，视觉统一。
        labels ? "h-11 gap-2.5 rounded-lg px-3" : "size-9 shrink-0 justify-center rounded-[9px]",
        active ? "bg-selected text-accent-ink" : "text-muted hover:bg-hover hover:text-ink",
      )}
    >
      <Icon name={icon} />
      {labels ? <span className="min-w-0 flex-1 truncate">{name}</span> : null}
      {labels && active ? <span className="size-1.5 shrink-0 rounded-full bg-current" /> : null}
    </Link>
  );
}

/** 展开态右缘的拖宽手柄：拖动实时改宽（松手落库），双击恢复默认宽。 */
function ResizeHandle() {
  const [dragging, setDragging] = useState(false);
  const { width } = useSidebarPrefs();

  const onPointerDown = (event: PointerEvent<HTMLDivElement>) => {
    if (event.button !== 0) return;
    // pointer capture 把后续 move/up 锁在手柄上，拖出侧栏仍连续跟手。
    event.currentTarget.setPointerCapture(event.pointerId);
    setDragging(true);
  };

  const onPointerMove = (event: PointerEvent<HTMLDivElement>) => {
    if (!dragging) return;
    event.preventDefault();
    const rect = event.currentTarget.parentElement?.getBoundingClientRect();
    if (rect) setSidebarWidth(clampSidebarWidth(event.clientX - rect.left), false);
  };

  const onPointerUp = (event: PointerEvent<HTMLDivElement>) => {
    if (!dragging) return;
    event.currentTarget.releasePointerCapture(event.pointerId);
    setDragging(false);
    // 所见即所得：松手把拖拽中的宽度落库。
    setSidebarWidth(width, true);
  };

  return (
    <div
      role="separator"
      aria-orientation="vertical"
      aria-label="调整侧边栏宽度"
      title="拖拽调整宽度，双击恢复默认"
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      onPointerCancel={onPointerUp}
      onDoubleClick={() => setSidebarWidth(null)}
      className="group absolute inset-y-0 right-0 z-10 w-1.5 cursor-col-resize touch-none select-none"
    >
      <div className={cn("mx-auto h-full w-0.5 transition-colors", dragging ? "bg-accent" : "bg-transparent group-hover:bg-accent/60")} />
    </div>
  );
}
