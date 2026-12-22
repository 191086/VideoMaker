"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { api, ApiError } from "@/lib/api";
import type { Project, ProjectStatus } from "@/lib/types";
import { Icon } from "@/components/icon";
import { ProjectCard } from "@/components/project-card";
import { CreateProjectDialog, RenameProjectDialog, DeleteProjectDialog } from "@/components/project-dialogs";
import { Shell, SidebarMenuButton } from "@/components/shell";
import { Alert, Button, Select, Spinner, STATUS_LABELS } from "@/components/ui";

const STATUS_OPTIONS: (ProjectStatus | "全部状态")[] = ["全部状态", "draft", "planned", "scripted", "storyboarded", "exported"];

/** 是否 macOS（快捷键徽章用）：客户端恒定值，服务端快照恒 false，水合后自动纠正，不会闪错。 */
const subscribeNoop = () => () => {};
function useIsMac() {
  return useSyncExternalStore(
    subscribeNoop,
    () => typeof navigator !== "undefined" && /mac/i.test(navigator.platform || navigator.userAgent),
    () => false,
  );
}

export default function AllProjectsPage() {
  const router = useRouter();
  const importRef = useRef<HTMLInputElement>(null);
  const [importError, setImportError] = useState<string | null>(null);
  const [importing, setImporting] = useState(false);
  const [projects, setProjects] = useState<Project[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState<string>("全部状态");
  const [sort, setSort] = useState("最近编辑");

  const importPackage = async (file: File | undefined) => {
    if (!file) return;
    setImporting(true);
    setImportError(null);
    try {
      const result = await api.importSharePackage(file);
      router.push(`/projects/${result.project_id}`);
    } catch (err) {
      setImportError(err instanceof ApiError ? err.message : String(err));
    } finally {
      setImporting(false);
    }
  };
  const [dialog, setDialog] = useState<{ type: "new" } | { type: "rename" | "delete"; project: Project } | null>(null);
  const [toast, setToast] = useState("");
  const search = useRef<HTMLInputElement>(null);
  const isMac = useIsMac();

  const load = useCallback(
    () =>
      api
        .listProjects()
        .then((data) => {
          setProjects(data);
          setError(null);
        })
        .catch((err: unknown) => setError(err instanceof ApiError ? err.message : String(err))),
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

  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        search.current?.focus();
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, []);

  const listed = useMemo(() => {
    const list = (projects ?? []).filter(
      (p) => (status === "全部状态" || p.status === status) && p.name.toLowerCase().includes(query.trim().toLowerCase()),
    );
    list.sort((a, b) => (sort === "项目名称" ? a.name.localeCompare(b.name, "zh-CN") : new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime()));
    return list;
  }, [projects, status, query, sort]);

  return (
    <Shell>
      <header className="flex min-h-[65px] flex-wrap items-center justify-between gap-2 border-b border-line px-4 sm:px-7 xl:px-9">
        <div className="flex min-w-0 items-center gap-2 text-sm font-semibold">
          <SidebarMenuButton />
          <Icon name="folder" />
          <span>全部项目</span>
        </div>
        <div className="flex items-center gap-2">
          <label className="flex min-h-11 max-w-[min(48vw,244px)] items-center gap-2 rounded-lg border border-line bg-panel px-2.5 text-muted">
            <Icon name="search" size={16} />
            <input
              ref={search}
              aria-label="搜索项目"
              placeholder="搜索项目..."
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              className="min-w-0 flex-1 bg-transparent text-sm text-ink placeholder:text-muted focus:outline-none"
            />
            <kbd className="hidden shrink-0 rounded border border-line px-1.5 py-0.5 font-sans text-xs text-muted sm:block">{isMac ? "⌘K" : "Ctrl K"}</kbd>
          </label>
        </div>
      </header>

      <main className="mx-auto max-w-[1680px] px-4 py-6 sm:px-7 xl:px-9">
        {error ? (
          <div className="mb-6">
            <Alert>{error}</Alert>
          </div>
        ) : null}

        {importError ? (
          <div className="mb-3">
            <Alert>导入失败：{importError}</Alert>
          </div>
        ) : null}

        <section>
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div>
              <h1 className="text-xl font-bold tracking-tight">{query ? "搜索结果" : "全部项目"}</h1>
              <p className="mt-1 text-sm text-muted">{query ? `找到 ${listed.length} 个项目` : `共 ${projects?.length ?? 0} 个项目`}</p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Button variant="secondary" loading={importing} onClick={() => importRef.current?.click()}>
                导入分享包
              </Button>
              <input
                ref={importRef}
                type="file"
                accept=".json,application/json"
                className="hidden"
                aria-label="选择项目分享包文件"
                onChange={(event) => {
                  void importPackage(event.target.files?.[0]);
                  event.target.value = "";
                }}
              />
              <label className="inline-flex min-h-11 items-center gap-2 rounded-lg border border-line bg-panel px-3 text-sm font-medium text-muted hover:bg-hover">
                <Icon name="clock" size={15} />
                <Select aria-label="项目排序" className="h-11 w-24 border-0 bg-transparent px-0 py-0" value={sort} onChange={(e) => setSort(e.target.value)}>
                  <option>最近编辑</option>
                  <option>项目名称</option>
                </Select>
              </label>
              <Select aria-label="项目状态筛选" className="h-11 w-auto bg-panel py-0 font-medium text-muted hover:bg-hover hover:text-ink" value={status} onChange={(e) => setStatus(e.target.value)}>
                {STATUS_OPTIONS.map((s) => (
                  <option key={s} value={s}>
                    {s === "全部状态" ? s : STATUS_LABELS[s]}
                  </option>
                ))}
              </Select>
              <Button variant="primary" onClick={() => setDialog({ type: "new" })}>
                <Icon name="plus" />
                新建项目
              </Button>
            </div>
          </div>

          {projects === null ? (
            <div className="flex items-center gap-2 py-10 text-sm text-muted">
              <Spinner className="h-4 w-4" /> 加载中
            </div>
          ) : listed.length === 0 ? (
            <div className="rounded-xl border border-dashed border-line py-12 text-center text-muted">没有符合条件的项目。</div>
          ) : (
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4 2xl:gap-4">
              {listed.map((project) => (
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
                      .catch((err: unknown) => setError(err instanceof ApiError ? err.message : String(err)));
                  }}
                />
              ))}
            </div>
          )}
        </section>
      </main>

      {dialog?.type === "new" ? <CreateProjectDialog template={null} close={() => setDialog(null)} /> : null}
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
