"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { api, describeError, friendlyMessage } from "@/lib/api";
import type { Project } from "@/lib/types";
import { Artwork } from "@/components/artwork";
import { Icon } from "@/components/icon";
import { ProjectCard } from "@/components/project-card";
import { CreateProjectDialog, RenameProjectDialog, DeleteProjectDialog } from "@/components/project-dialogs";
import { Shell, SidebarMenuButton } from "@/components/shell";
import { TemplateSection, type Template } from "@/components/templates";
import { Alert, Button, Select, Spinner } from "@/components/ui";

export default function Dashboard() {
  const router = useRouter();
  const [projects, setProjects] = useState<Project[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sort, setSort] = useState("最近编辑");
  const [dialog, setDialog] = useState<{ type: "new"; template: Template | null } | { type: "rename" | "delete"; project: Project } | null>(null);
  const [toast, setToast] = useState("");

  const load = useCallback(
    () =>
      api
        .listProjects()
        .then((data) => {
          setProjects(data);
          setError(null);
        })
        .catch((err: unknown) => setError(friendlyMessage(describeError(err)).message)),
    [],
  );

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(""), 3200);
    return () => clearTimeout(timer);
  }, [toast]);

  const recent = useMemo(() => {
    const list = [...(projects ?? [])];
    list.sort((a, b) => (sort === "项目名称" ? a.name.localeCompare(b.name, "zh-CN") : new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime()));
    return list.slice(0, 4);
  }, [projects, sort]);

  return (
    <Shell>
      <header className="flex min-h-[65px] flex-wrap items-center justify-between gap-2 border-b border-line px-4 sm:px-7 xl:px-9">
        <div className="flex min-w-0 items-center gap-2 text-sm font-semibold">
          <SidebarMenuButton />
          <Icon name="grid" />
          <span>工作台</span>
        </div>
        <div className="flex items-center gap-2">
          <label className="inline-flex min-h-11 items-center gap-2 rounded-lg border border-line bg-panel px-3 text-sm font-medium text-muted hover:bg-hover">
            <Icon name="clock" size={15} />
            <Select aria-label="项目排序" className="h-11 w-24 border-0 bg-transparent px-0 py-0" value={sort} onChange={(e) => setSort(e.target.value)}>
              <option>最近编辑</option>
              <option>项目名称</option>
            </Select>
          </label>
        </div>
      </header>

      <main className="mx-auto max-w-[1680px] px-4 py-6 sm:px-7 xl:px-9">
        {error ? (
          <div className="mb-6">
            <Alert>{error}</Alert>
          </div>
        ) : null}

        <section className="relative isolate flex min-h-[254px] overflow-hidden rounded-2xl border border-[#303437] bg-[#181b1e] text-white">
          <div className="relative z-10 flex max-w-full flex-col items-start justify-center p-6 sm:p-8 xl:px-9">
            <span className="mb-3 inline-flex items-center gap-2 rounded-md border border-[#434f35] bg-[#282f22] px-2.5 py-1.5 text-xs font-semibold tracking-[.1em] text-accent">
              <Icon name="sparkle" size={13} /> AI 科普创作工作台
            </span>
            <h1 className="font-display text-[clamp(28px,3.05vw,47px)] leading-[1.24] font-bold tracking-[-.045em]">
              让算法<span className="text-accent">动起来</span>
              <span className="text-accent">.</span>
            </h1>
            <p className="mt-3 max-w-[460px] text-sm leading-6 text-[#c1c5cd]">
              从技术主题到可编辑的算法动画短视频。
              <br className="hidden sm:block" />
              在一个工作台完成策划、分镜、配音与导出。
            </p>
            <Button variant="primary" className="mt-5" onClick={() => setDialog({ type: "new", template: null })}>
              <Icon name="plus" size={18} />
              创建新项目
              <Icon name="arrow" size={16} />
            </Button>
          </div>
          <div className="absolute inset-y-0 right-0 hidden w-[58%] sm:block">
            <Artwork art="gradient" hero />
            <div className="absolute inset-y-0 left-0 w-[20%] bg-gradient-to-r from-[#181b1e] to-transparent" />
            <span className="absolute top-4 right-5 rounded border border-[#45513b] bg-[#1d241c] px-2 py-1 font-mono text-xs tracking-wider text-[#d5e7bd]">
              01 / ALGORITHM VISUAL
            </span>
          </div>
        </section>

        <section className="mt-6">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-xl font-bold tracking-tight">最近项目</h2>
              <p className="mt-1 text-sm text-muted">继续上次的创作，或开启一个新主题。</p>
            </div>
            <Link href="/projects" className="text-sm font-medium text-muted transition-colors hover:bg-hover hover:text-ink inline-flex min-h-11 items-center gap-2 rounded-lg px-3">
              全部项目
              <Icon name="right" size={16} />
            </Link>
          </div>
          {projects === null ? (
            <div className="flex items-center gap-2 py-10 text-sm text-muted">
              <Spinner className="h-4 w-4" /> 加载中
            </div>
          ) : recent.length === 0 && !error ? (
            <div className="rounded-xl border border-dashed border-line py-12 text-center text-muted">还没有项目。创建一个，或从下方模板开始。</div>
          ) : (
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4 2xl:gap-4">
              {recent.map((project) => (
                <ProjectCard
                  key={project.id}
                  project={project}
                  onOpen={(p) => router.push(`/projects/${p.id}`)}
                  onRename={(p) => setDialog({ type: "rename", project: p })}
                  onDelete={(p) => setDialog({ type: "delete", project: p })}
                  onDuplicate={(p) => {
                    api
                      .duplicateProject(p.id)
                      .then(() => {
                        setToast(`已复制「${p.name}」`);
                        load();
                      })
                      .catch((err: unknown) => setError(friendlyMessage(describeError(err)).message));
                  }}
                />
              ))}
            </div>
          )}
        </section>

        <TemplateSection compact choose={(template) => setDialog({ type: "new", template })} />
      </main>

      {dialog?.type === "new" ? <CreateProjectDialog template={dialog.template} close={() => setDialog(null)} /> : null}
      {dialog?.type === "rename" ? (
        <RenameProjectDialog
          project={dialog.project}
          close={() => setDialog(null)}
          onRenamed={() => {
            setToast("项目已重命名");
            load();
          }}
        />
      ) : null}
      {dialog?.type === "delete" ? (
        <DeleteProjectDialog
          project={dialog.project}
          close={() => setDialog(null)}
          onDeleted={() => {
            setToast("项目已删除");
            load();
          }}
        />
      ) : null}

      {toast ? (
        <div role="status" className="fixed right-4 bottom-4 z-50 flex max-w-[calc(100%-2rem)] items-center gap-2 rounded-xl border border-line bg-selected px-4 py-3 text-sm text-accent-ink shadow-xl">
          <Icon name="check" />
          {toast}
        </div>
      ) : null}
    </Shell>
  );
}
