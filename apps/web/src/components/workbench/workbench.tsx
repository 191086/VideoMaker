"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { translateElement, type Point, type SubtitleCue } from "@videomaker/animation";
import { parseScene, type Scene, type SceneInput, type SceneIssue } from "@videomaker/scene-dsl";
import { ApiError, api } from "@/lib/api";
import { useHistory, useUndoShortcuts } from "@/lib/history";
import type { ProjectDetail, RenderJob, Shot } from "@/lib/types";
import { Alert, Badge, Button, ProgressBar, Spinner } from "@/components/ui";
import { Inspector } from "./inspector";
import { ScenePlayer } from "./scene-player";
import { ShotList } from "./shot-list";

type ShotPatch = Partial<Pick<Shot, "title" | "narration" | "visual" | "duration" | "scene" | "subtitles">>;

type SaveState = "idle" | "saving" | "saved" | "error";

function describeError(error: unknown): string {
  if (error instanceof ApiError) {
    const lines = error.issues.map((issue) => `${issue.path}: ${issue.message}`);
    return [error.message, ...lines].join("\n");
  }
  return error instanceof Error ? error.message : String(error);
}

function shotPatch(shot: Shot): ShotPatch {
  return {
    title: shot.title,
    narration: shot.narration,
    visual: shot.visual,
    duration: shot.duration,
    scene: shot.scene,
    subtitles: shot.subtitles,
  };
}

export function Workbench({ projectId }: { projectId: string }) {
  const [project, setProject] = useState<ProjectDetail | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selectedShotId, setSelectedShotId] = useState<string | null>(null);
  const [selectedElementId, setSelectedElementId] = useState<string | null>(null);
  const [sceneIssues, setSceneIssues] = useState<SceneIssue[]>([]);
  const [job, setJob] = useState<RenderJob | null>(null);
  const [saveState, setSaveState] = useState<SaveState>("idle");
  const [showPlan, setShowPlan] = useState(false);

  const history = useHistory<Shot[]>([]);
  const shots = history.present;
  const synced = useRef(new Map<string, string>());
  const pending = useRef(new Map<string, { timer: ReturnType<typeof setTimeout>; patch: ShotPatch }>());

  const markSynced = useCallback((list: Shot[]) => {
    synced.current = new Map(list.map((shot) => [shot.id, JSON.stringify(shot)]));
  }, []);

  const applyDetail = useCallback(
    (detail: ProjectDetail, selectShotId?: string | null) => {
      setProject(detail);
      history.reset(detail.shots);
      markSynced(detail.shots);
      setSceneIssues([]);
      const target = selectShotId && detail.shots.some((s) => s.id === selectShotId) ? selectShotId : (detail.shots[0]?.id ?? null);
      setSelectedShotId(target);
      setSelectedElementId(null);
    },
    [history, markSynced],
  );

  useEffect(() => {
    api
      .getProject(projectId)
      .then((detail) => applyDetail(detail))
      .catch((err: unknown) => setLoadError(describeError(err)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId]);

  // 任意来源（编辑、撤销、重做）导致的分镜变化都通过这里自动保存。
  const scheduleSave = useCallback((shotId: string, patch: ShotPatch, snapshot: string, delay = 600) => {
    const entry = pending.current.get(shotId);
    if (entry) clearTimeout(entry.timer);
    const merged = { ...(entry?.patch ?? {}), ...patch };
    const timer = setTimeout(() => {
      pending.current.delete(shotId);
      api
        .updateShot(shotId, merged)
        .then(() => {
          synced.current.set(shotId, snapshot);
          setSaveState("saved");
        })
        .catch((err: unknown) => {
          setSaveState("error");
          setError(describeError(err));
        });
    }, delay);
    pending.current.set(shotId, { timer, patch: merged });
    setSaveState("saving");
  }, []);

  useEffect(() => {
    if (shots.length === 0) return;
    for (const shot of shots) {
      const snapshot = JSON.stringify(shot);
      if (synced.current.get(shot.id) !== snapshot) {
        scheduleSave(shot.id, shotPatch(shot), snapshot);
      }
    }
  }, [shots, scheduleSave]);

  useEffect(() => {
    const map = pending.current;
    return () => {
      map.forEach((entry) => clearTimeout(entry.timer));
      map.clear();
    };
  }, []);

  // 渲染任务轮询
  useEffect(() => {
    if (!job || (job.status !== "pending" && job.status !== "running")) return;
    const timer = setInterval(() => {
      api
        .getRenderJob(job.id)
        .then((next) => {
          setJob(next);
          if (next.status === "succeeded") setProject((prev) => (prev ? { ...prev, status: "exported" } : prev));
        })
        .catch((err: unknown) => setError(describeError(err)));
    }, 2000);
    return () => clearInterval(timer);
  }, [job]);

  useUndoShortcuts(history.undo, history.redo);

  const selectedShot = useMemo(() => shots.find((s) => s.id === selectedShotId) ?? shots[0] ?? null, [shots, selectedShotId]);

  const run = useCallback(
    async (label: string, task: () => Promise<void>) => {
      setBusy(label);
      setError(null);
      try {
        await task();
      } catch (err) {
        setError(describeError(err));
      } finally {
        setBusy(null);
      }
    },
    [],
  );

  const patchShot = useCallback(
    (patch: ShotPatch) => {
      if (!selectedShot) return;
      history.set((list) => list.map((s) => (s.id === selectedShot.id ? { ...s, ...patch } : s)));
    },
    [history, selectedShot],
  );

  const commitScene = useCallback(
    (scene: Scene) => {
      if (!selectedShot) return;
      history.set((list) => list.map((s) => (s.id === selectedShot.id ? { ...s, scene, dsl_status: "ok" as const, dsl_errors: null } : s)));
    },
    [history, selectedShot],
  );

  const mutateScene = useCallback(
    (mutate: (scene: SceneInput) => unknown) => {
      if (!selectedShot?.scene) return;
      const candidate = mutate(selectedShot.scene as unknown as SceneInput);
      const result = parseScene(candidate);
      if (!result.success) {
        setSceneIssues(result.issues);
        return;
      }
      setSceneIssues([]);
      commitScene(result.data);
    },
    [commitScene, selectedShot],
  );

  const changeElementProps = useCallback(
    (elementId: string, props: Record<string, unknown>) => {
      mutateScene((scene) => ({
        ...scene,
        elements: scene.elements.map((e) => (e.id === elementId ? { ...e, props } : e)),
      }));
    },
    [mutateScene],
  );

  const deleteElement = useCallback(
    (elementId: string) => {
      mutateScene((scene) => ({
        ...scene,
        elements: scene.elements.filter((e) => e.id !== elementId),
        animations: (scene.animations ?? []).filter((a) => a.target !== elementId),
      }));
    },
    [mutateScene],
  );

  const changeAnimations = useCallback(
    (animations: unknown[]) => {
      mutateScene((scene) => ({ ...scene, animations }));
    },
    [mutateScene],
  );

  const changeSubtitles = useCallback(
    (cues: SubtitleCue[]) => {
      patchShot({ subtitles: cues });
    },
    [patchShot],
  );

  // 画布拖动：整条运动轨迹随元素平移，一次拖动 = 一条撤销记录 + 一次自动保存。
  const dragElement = useCallback(
    (elementId: string, delta: Point) => {
      mutateScene((scene) => translateElement(scene as Scene, elementId, delta));
    },
    [mutateScene],
  );

  const aiEdit = useCallback(
    async (instruction: string) => {
      if (!selectedShot) return;
      try {
        const saved = await api.aiEditShot(selectedShot.id, instruction);
        history.set((list) => list.map((s) => (s.id === saved.id ? { ...s, ...saved } : s)));
        synced.current.set(saved.id, JSON.stringify(saved));
        setSceneIssues([]);
      } catch (err) {
        if (err instanceof ApiError && err.issues.length > 0) {
          throw new Error([err.message, ...err.issues.map((i) => `${i.path}: ${i.message}`)].join("\n"));
        }
        throw err;
      }
    },
    [history, selectedShot],
  );

  const ttsShot = useCallback(
    async (voice?: string) => {
      if (!selectedShot) return;
      const saved = await api.ttsShot(selectedShot.id, voice);
      history.set((list) => list.map((s) => (s.id === saved.id ? { ...s, ...saved } : s)));
      synced.current.set(saved.id, JSON.stringify(saved));
    },
    [history, selectedShot],
  );

  const refresh = useCallback(async () => {
    const detail = await api.getProject(projectId);
    applyDetail(detail, selectedShotId);
  }, [applyDetail, projectId, selectedShotId]);

  const addShot = () =>
    run("新增分镜", async () => {
      await api.addShot(projectId, { after_shot_id: selectedShot?.id ?? null });
      await refresh();
    });

  const deleteShot = (shotId: string) => {
    if (!window.confirm("删除这个分镜？")) return;
    run("删除分镜", async () => {
      await api.deleteShot(shotId);
      await refresh();
    });
  };

  const moveShot = (shotId: string, direction: -1 | 1) => {
    const index = shots.findIndex((s) => s.id === shotId);
    const target = index + direction;
    if (index < 0 || target < 0 || target >= shots.length) return;
    const next = [...shots];
    [next[index], next[target]] = [next[target], next[index]];
    history.set(next);
    api.reorderShots(projectId, next.map((s) => s.id)).catch((err: unknown) => setError(describeError(err)));
  };

  const generatePlan = () =>
    run("生成策划", async () => {
      const updated = await api.generatePlan(projectId);
      setProject((prev) => (prev ? { ...prev, ...updated, shots: prev.shots } : prev));
      setShowPlan(true);
    });

  const generateScript = () =>
    run("生成脚本", async () => {
      if (shots.length > 0 && !window.confirm("重新生成脚本会替换当前全部分镜（含场景与配音），继续？")) return;
      applyDetail(await api.generateScript(projectId));
    });

  const generateStoryboard = () =>
    run("生成分镜场景", async () => {
      const allOk = shots.length > 0 && shots.every((s) => s.dsl_status === "ok" && s.scene);
      if (allOk && !window.confirm("所有分镜都已有场景，重新生成会覆盖现有场景，继续？")) return;
      applyDetail(await api.generateStoryboard(projectId, allOk));
    });

  const generateTTS = () =>
    run("AI 配音", async () => {
      const detail = await api.generateTTS(projectId);
      setProject((prev) => (prev ? { ...prev, ...detail } : detail));
      history.replace(detail.shots);
      markSynced(detail.shots);
    });

  const exportVideo = () =>
    run("导出", async () => {
      setJob(await api.exportProject(projectId));
    });

  if (loadError) {
    return (
      <main className="mx-auto max-w-3xl px-6 py-10 text-slate-100">
        <Alert tone="error">{loadError}</Alert>
        <Link href="/" className="mt-4 inline-block text-sm text-indigo-400">
          ← 返回项目列表
        </Link>
      </main>
    );
  }

  if (!project) {
    return (
      <main className="flex h-screen items-center justify-center text-slate-400">
        <Spinner className="h-6 w-6" />
      </main>
    );
  }

  return (
    <main className="flex h-screen flex-col bg-slate-950 text-slate-100">
      <header className="flex items-center gap-3 border-b border-slate-800 px-4 py-2">
        <Link href="/" className="text-slate-500 hover:text-slate-200" title="返回项目列表">
          ←
        </Link>
        <div className="min-w-0">
          <h1 className="truncate text-sm font-semibold">{project.name}</h1>
          <p className="truncate text-xs text-slate-500">{project.topic}</p>
        </div>
        <Badge status={project.status} />
        <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[11px] text-slate-400">
          {project.llm_provider === "mock" ? "Mock 导演" : "AI 导演"}
        </span>
        <div className="ml-auto flex items-center gap-2">
          {saveState === "saving" ? <span className="text-xs text-slate-500">保存中…</span> : null}
          {saveState === "saved" ? <span className="text-xs text-emerald-400/80">已保存</span> : null}
          <Button size="sm" variant="ghost" onClick={history.undo} disabled={!history.canUndo || !!busy} title="撤销 (⌘Z)">
            ↶
          </Button>
          <Button size="sm" variant="ghost" onClick={history.redo} disabled={!history.canRedo || !!busy} title="重做 (⇧⌘Z)">
            ↷
          </Button>
          <span className="mx-1 h-5 w-px bg-slate-800" />
          <Button size="sm" variant="ghost" onClick={() => setShowPlan((v) => !v)}>
            策划
          </Button>
          <Button size="sm" onClick={generatePlan} loading={busy === "生成策划"} disabled={!!busy}>
            生成策划
          </Button>
          <Button size="sm" onClick={generateScript} loading={busy === "生成脚本"} disabled={!!busy}>
            生成脚本
          </Button>
          <Button size="sm" onClick={generateStoryboard} loading={busy === "生成分镜场景"} disabled={!!busy || shots.length === 0}>
            生成分镜
          </Button>
          <Button size="sm" onClick={generateTTS} loading={busy === "AI 配音"} disabled={!!busy || shots.length === 0}>
            AI 配音
          </Button>
          <Button size="sm" variant="primary" onClick={exportVideo} loading={busy === "导出"} disabled={!!busy || shots.length === 0 || !!job}>
            导出 MP4
          </Button>
        </div>
      </header>

      {error ? (
        <div className="px-4 pt-3">
          <Alert tone="error">
            <pre className="whitespace-pre-wrap font-sans">{error}</pre>
          </Alert>
        </div>
      ) : null}

      {job ? (
        <div className="flex items-center gap-3 px-4 pt-3 text-xs">
          {job.status === "succeeded" ? (
            <>
              <Badge status="succeeded" />
              <a href={api.downloadUrl(job.id)} className="text-emerald-300 underline">
                下载 MP4
              </a>
              <button type="button" className="text-slate-500 hover:text-slate-300" onClick={() => setJob(null)}>
                关闭
              </button>
            </>
          ) : job.status === "failed" ? (
            <>
              <Badge status="failed" />
              <span className="text-rose-300">{job.error}</span>
              <button type="button" className="text-slate-500 hover:text-slate-300" onClick={() => setJob(null)}>
                关闭
              </button>
            </>
          ) : (
            <>
              <Badge status={job.status} />
              <ProgressBar value={job.progress} className="max-w-xs" />
              <span className="text-slate-400">{job.current_step}</span>
            </>
          )}
        </div>
      ) : null}

      <div className="grid min-h-0 flex-1 grid-cols-[280px_minmax(0,1fr)_360px] gap-4 p-4">
        <aside className="flex min-h-0 flex-col gap-3">
          {showPlan && project.plan ? (
            <div className="max-h-[40%] overflow-y-auto rounded-xl border border-slate-800 bg-slate-900/60 p-3 text-xs">
              <div className="mb-1 font-medium text-slate-200">{project.plan.title}</div>
              <ul className="list-disc pl-4 text-slate-400">
                {project.plan.core_points.map((point, i) => (
                  <li key={i}>{point}</li>
                ))}
              </ul>
              <div className="mt-2 space-y-1">
                {project.plan.outline.map((section, i) => (
                  <div key={i}>
                    <span className="text-slate-300">{section.title}</span>
                    <span className="text-slate-500"> — {section.goal}</span>
                  </div>
                ))}
              </div>
            </div>
          ) : null}
          <div className="min-h-0 flex-1">
            <ShotList
              shots={shots}
              selectedId={selectedShot?.id ?? null}
              onSelect={(id) => {
                setSelectedShotId(id);
                setSelectedElementId(null);
                setSceneIssues([]);
              }}
              onMove={moveShot}
              onDelete={deleteShot}
              onAdd={addShot}
              disabled={!!busy}
            />
          </div>
        </aside>

        <section className="min-h-0">
          <ScenePlayer
            shot={selectedShot}
            selectedElementId={selectedElementId}
            onSelectElement={(id) => setSelectedElementId((prev) => (prev === id ? null : id))}
            onDragStartElement={setSelectedElementId}
            onDragElement={dragElement}
          />
        </section>

        <aside className="min-h-0">
          <Inspector
            shot={selectedShot}
            selectedElementId={selectedElementId}
            sceneIssues={sceneIssues}
            onSelectElement={setSelectedElementId}
            onPatchShot={patchShot}
            onChangeElementProps={changeElementProps}
            onDeleteElement={deleteElement}
            onChangeAnimations={changeAnimations}
            onChangeSubtitles={changeSubtitles}
            onAiEdit={async (instruction) => run("AI 修改", () => aiEdit(instruction))}
            onTTS={async (voice) => run("配音", () => ttsShot(voice))}
            busy={!!busy}
          />
        </aside>
      </div>
    </main>
  );
}
