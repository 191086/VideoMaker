"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { Project } from "@/lib/types";
import { Alert, Badge, Button, Field, Input, Spinner, STATUS_LABELS } from "@/components/ui";

const STEPS = ["planned", "scripted", "storyboarded", "exported"];

export default function Dashboard() {
  const [projects, setProjects] = useState<Project[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState({ name: "", topic: "", audience: "" });
  const [creating, setCreating] = useState(false);
  const router = useRouter();

  const load = () =>
    api
      .listProjects()
      .then((data) => {
        setProjects(data);
        setError(null);
      })
      .catch((err: unknown) => setError(err instanceof Error ? err.message : String(err)));

  useEffect(() => {
    load();
  }, []);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!form.topic.trim()) return;
    setCreating(true);
    try {
      const project = await api.createProject({
        name: form.name.trim() || form.topic.trim(),
        topic: form.topic.trim(),
        audience: form.audience.trim() || null,
      });
      setForm({ name: "", topic: "", audience: "" });
      await load();
      router.push(`/projects/${project.id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    } finally {
      setCreating(false);
    }
  };

  const remove = async (project: Project) => {
    if (!window.confirm(`删除项目「${project.name}」？分镜、配音与成片都会被删除。`)) return;
    try {
      await api.deleteProject(project.id);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  return (
    <main className="mx-auto max-w-6xl px-6 py-10 text-slate-100">
      <header className="mb-8 flex items-end justify-between">
        <div>
          <h1 className="text-2xl font-semibold">VideoMaker</h1>
          <p className="mt-1 text-sm text-slate-400">从一个算法主题出发，生成可编辑、可导出的科普视频。</p>
        </div>
      </header>

      {error ? <div className="mb-6"><Alert>{error}</Alert></div> : null}

      <form onSubmit={submit} className="mb-10 grid gap-4 rounded-xl border border-slate-800 bg-slate-900/60 p-5 md:grid-cols-[1fr_1fr_1fr_auto] md:items-end">
        <Field label="项目名称" hint="留空则使用主题">
          <Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="梯度下降 60 秒讲清楚" />
        </Field>
        <Field label="技术主题">
          <Input value={form.topic} onChange={(e) => setForm({ ...form, topic: e.target.value })} placeholder="梯度下降" required />
        </Field>
        <Field label="目标受众" hint="可选">
          <Input value={form.audience} onChange={(e) => setForm({ ...form, audience: e.target.value })} placeholder="算法工程师" />
        </Field>
        <Button variant="primary" type="submit" loading={creating} disabled={!form.topic.trim()}>
          新建项目
        </Button>
      </form>

      <section>
        <h2 className="mb-3 text-sm font-medium text-slate-400">项目</h2>
        {projects === null ? (
          <div className="flex items-center gap-2 text-sm text-slate-400">
            <Spinner className="h-4 w-4" /> 加载中
          </div>
        ) : projects.length === 0 ? (
          <p className="rounded-lg border border-dashed border-slate-800 p-8 text-center text-sm text-slate-500">
            还没有项目。输入一个算法主题开始创作。
          </p>
        ) : (
          <ul className="grid gap-3 md:grid-cols-2">
            {projects.map((project) => (
              <li key={project.id} className="group flex items-start justify-between gap-3 rounded-xl border border-slate-800 bg-slate-900/60 p-4 transition hover:border-slate-700">
                <Link href={`/projects/${project.id}`} className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="truncate font-medium">{project.name}</span>
                    <Badge status={project.status} />
                    <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[11px] text-slate-400">
                      {project.llm_provider === "mock" ? "Mock 导演" : "AI 导演"}
                    </span>
                  </div>
                  <p className="mt-1 truncate text-sm text-slate-400">主题：{project.topic}</p>
                  <div className="mt-3 flex items-center gap-1">
                    {STEPS.map((step) => (
                      <span
                        key={step}
                        title={STATUS_LABELS[step]}
                        className={
                          STEPS.indexOf(project.status as (typeof STEPS)[number]) >= STEPS.indexOf(step as (typeof STEPS)[number])
                            ? "h-1.5 w-8 rounded-full bg-indigo-500"
                            : "h-1.5 w-8 rounded-full bg-slate-800"
                        }
                      />
                    ))}
                  </div>
                </Link>
                <Button variant="danger" size="sm" onClick={() => remove(project)} className="opacity-0 transition group-hover:opacity-100">
                  删除
                </Button>
              </li>
            ))}
          </ul>
        )}
      </section>
    </main>
  );
}
