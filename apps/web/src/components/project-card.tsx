"use client";

import { useEffect, useRef, useState } from "react";
import { artColors, artForProject, artLabels, Artwork } from "./artwork";
import { Icon } from "./icon";
import { iconButton, quietButton } from "./ui";
import { relativeTime } from "@/lib/utils";
import { cn } from "@/lib/utils";
import type { Project } from "@/lib/types";

interface ProjectCardProps {
  project: Project;
  onOpen: (project: Project) => void;
  onRename: (project: Project) => void;
  onDelete: (project: Project) => void;
}

export function ProjectCard({ project, onOpen, onRename, onDelete }: ProjectCardProps) {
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
          <span
            className="absolute top-2.5 left-2.5 rounded bg-[#121518] px-1.5 py-1 font-mono text-xs tracking-tight"
            style={{ color: artColors[art] }}
          >
            {artLabels[art]}
          </span>
          <span className="absolute right-2.5 bottom-2 max-w-[70%] truncate rounded bg-[#101215] px-1.5 py-0.5 font-mono text-xs text-white">
            {project.llm_provider === "mock" ? "MOCK" : "AI"}
          </span>
        </div>
        <div className="px-3.5 pt-3 pb-3.5">
          <h2 className="truncate pr-7 text-sm font-bold">{project.name}</h2>
          <p className="mt-1 truncate text-xs text-muted">主题：{project.topic}</p>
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
