"use client";

import { useEffect, useRef, useState } from "react";
import { artColors, artForProject, artLabels, Artwork } from "./artwork";
import { Icon } from "./icon";
import { iconButton, quietButton } from "./ui";
import { formatClock, relativeTime } from "@/lib/utils";
import { cn } from "@/lib/utils";
import { mediaUrl } from "@/lib/api";
import type { Project } from "@/lib/types";

interface ProjectCardProps {
  project: Project;
  onOpen: (project: Project) => void;
  onRename: (project: Project) => void;
  onDelete: (project: Project) => void;
  onDuplicate: (project: Project) => void;
}

export function ProjectCard({ project, onOpen, onRename, onDelete, onDuplicate }: ProjectCardProps) {
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!menuOpen) return;
    const outside = (e: PointerEvent) => {
      if (e.target instanceof Node && !menuRef.current?.contains(e.target)) setMenuOpen(false);
    };
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [menuOpen]);

  const art = artForProject(project.id, project.topic);

  return (
    <article className="group relative min-w-0 rounded-xl border border-line bg-panel transition-colors hover:border-[#555a51]">
      <button type="button" onClick={() => onOpen(project)} className="block w-full rounded-xl text-left">
        <div className="relative h-[123px] overflow-hidden rounded-t-[11px] border-b border-line">
          <Artwork art={art} />
          {/* 有封面（导出后自动取成片首帧）时盖在装饰图上；没有封面就露出装饰图。 */}
          {project.cover_url ? (
            <div
              className="absolute inset-0 bg-cover bg-center"
              style={{ backgroundImage: `url(${JSON.stringify(mediaUrl(project.cover_url))})` }}
              role="img"
              aria-label={`${project.name} 的封面`}
            />
          ) : null}
          <span
            className="absolute top-2.5 left-2.5 rounded bg-[#121518] px-1.5 py-1 font-mono text-xs tracking-tight"
            style={{ color: artColors[art] }}
          >
            {artLabels[art]}
          </span>
          {project.llm_provider ? (
            <span className="absolute right-2.5 bottom-2 max-w-[70%] truncate rounded bg-[#101215] px-1.5 py-0.5 font-mono text-xs text-white">
              {/* 与工作台的导演徽章同一口径：mock 显 MOCK，其余显 AI；未落值不渲染胶囊。 */}
              {project.llm_provider === "mock" ? "MOCK" : "AI"}
            </span>
          ) : null}
        </div>
        <div className="px-3.5 pt-3 pb-3.5">
          <h2 className="truncate pr-7 text-sm font-bold">{project.name}</h2>
          <p className="mt-1 truncate text-xs text-muted">
            主题：{project.topic}
            {/* 基本信息：总时长与画幅比例（PRD §5.1）。 */}
            {project.duration > 0 ? (
              <>
                <span className="mx-1.5 text-muted/50">·</span>
                <span className="font-mono">{formatClock(project.duration)}</span>
              </>
            ) : null}
            <span className="mx-1.5 text-muted/50">·</span>
            <span className="font-mono">{project.aspect_ratio}</span>
          </p>
          <div className="mt-2.5 flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs">
            <span
              className={cn(
                "inline-flex items-center gap-1.5 rounded px-1.5 py-0.5",
                project.status === "exported"
                  ? "bg-success-panel text-success"
                  : project.status === "draft"
                    ? "bg-hover text-muted"
                    : "bg-warning-panel text-warning",
              )}
            >
              <span className="size-1.5 rounded-full bg-current" />
              {{ draft: "草稿", planned: "已策划", scripted: "已生成脚本", storyboarded: "已生成分镜", exported: "已导出" }[project.status]}
            </span>
            <span className="ml-auto text-muted">{relativeTime(project.updated_at)}</span>
          </div>
        </div>
      </button>
      <div ref={menuRef}>
        <button
          type="button"
          aria-label={`${project.name}的项目操作`}
          aria-expanded={menuOpen}
          onClick={() => setMenuOpen(!menuOpen)}
          className={cn(iconButton, "absolute top-[124px] right-0.5")}
        >
          <Icon name="more" size={17} />
        </button>
        {menuOpen ? (
          <div className="absolute top-[168px] right-2 z-20 min-w-28 rounded-lg border border-line bg-panel p-1 shadow-xl">
            <button
              type="button"
              className={cn(quietButton, "w-full justify-start")}
              onClick={() => {
                setMenuOpen(false);
                onRename(project);
              }}
            >
              重命名
            </button>
            <button
              type="button"
              className={cn(quietButton, "w-full justify-start")}
              onClick={() => {
                setMenuOpen(false);
                onDuplicate(project);
              }}
            >
              复制项目
            </button>
            <button
              type="button"
              className={cn(quietButton, "w-full justify-start text-danger")}
              onClick={() => {
                setMenuOpen(false);
                onDelete(project);
              }}
            >
              删除项目
            </button>
          </div>
        ) : null}
      </div>
    </article>
  );
}
