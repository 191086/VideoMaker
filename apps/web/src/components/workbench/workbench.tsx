"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { expandLayout, translateElement, validateLayout, type Point, type SubtitleCue } from "@videomaker/animation";
import {
  DSL_VERSION,
  DESIGN_TOKENS,
  PALETTE_NAMES,
  parseScene,
  type MotionType,
  type Scene,
  type SceneIssue,
  type SceneLayout,
  type StylePalette,
  type StylePreset,
} from "@videomaker/scene-dsl";
import { ApiError, api } from "@/lib/api";
import { useHistory, useUndoShortcuts } from "@/lib/history";
import type { ProjectDetail, RefineResult, RenderJob, Shot } from "@/lib/types";
import { Alert, Badge, Button, ProgressBar, Select, Spinner, iconButton } from "@/components/ui";
import { Icon } from "@/components/icon";
import { Shell, SidebarMenuButton } from "@/components/shell";
import { Inspector } from "./inspector";
import { ScenePlayer } from "./scene-player";
import { ShotList } from "./shot-list";

type ShotPatch = Partial<
  Pick<Shot, "title" | "narration" | "visual" | "duration" | "scene" | "layout" | "locked_elements" | "subtitles">
>;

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
    layout: shot.layout,
    locked_elements: shot.locked_elements,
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
  const [showStyle, setShowStyle] = useState(false);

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
    (mutate: (scene: Scene) => unknown) => {
      if (!selectedShot?.scene) return;
      const candidate = mutate(selectedShot.scene);
      const result = parseScene(candidate);
      if (!result.success) {
        setSceneIssues(result.issues);
        return;
      }
      // 结构校验通过后，再跑一遍布局 lint（安全区 / 重叠 / 文本溢出 / 对比度）。
      // 这里只提示不阻塞：用户仍可保存，渲染前 SceneRenderer 还会做安全区钳制。
      setSceneIssues(validateLayout(result.data));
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

  // 语义化布局编辑：客户端展开原型，校验后同时保存 scene 与 layout。
  const applyLayout = useCallback(
    (layout: SceneLayout) => {
      if (!selectedShot) return;
      const base: Scene = selectedShot.scene ?? {
        dsl_version: DSL_VERSION,
        scene_id: selectedShot.id,
        title: selectedShot.title,
        duration: selectedShot.duration,
        // 背景跟随设计令牌，而不是写死的色值。
        canvas: { width: 1080, height: 1920, background: "background" },
        elements: [],
        animations: [],
        transition: { type: "none", duration: 0 },
        narration_ref: selectedShot.id,
      };
      const expansion = expandLayout({ ...base, elements: [], layout }, layout);
      const candidate = {
        ...base,
        elements: expansion.elements,
        animations: expansion.animations,
        layout: undefined,
      };
      const result = parseScene(candidate);
      if (!result.success) {
        setSceneIssues(result.issues);
        return;
      }
      setSceneIssues(validateLayout(result.data));
      history.set((list) =>
        list.map((s) =>
          s.id === selectedShot.id
            ? { ...s, scene: result.data, layout, dsl_status: "ok" as const, dsl_errors: null }
            : s,
        ),
      );
    },
    [history, selectedShot],
  );

  // 项目级样式预设：决定分镜使用哪一组设计令牌。影响后续生成的分镜场景；
  // 已有场景保留生成时的预设，点击「应用到全部分镜」后才整体切换。
  const updateStyle = useCallback(
    (patch: Partial<StylePreset>) => {
      if (!project) return;
      const current: StylePreset = project.style_preset ?? {
        palette: "emerald",
        fontScale: 1,
        motion: "normal",
      };
      const next = { ...current, ...patch };
      setProject((prev) => (prev ? { ...prev, style_preset: next } : prev));
      api.updateProject(projectId, { style_preset: next }).catch((err: unknown) => setError(describeError(err)));
    },
    [project, projectId],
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

  const aiRefine = useCallback(async (): Promise<RefineResult> => {
    if (!selectedShot) throw new Error("请先选择一个分镜");
    const result = await api.aiRefineShot(selectedShot.id);
    // 评分没有提高时后端保留原场景：不写历史，避免多出一条空撤销记录。
    if (result.changed) {
      history.set((list) => list.map((s) => (s.id === result.shot.id ? { ...s, ...result.shot } : s)));
      synced.current.set(result.shot.id, JSON.stringify(result.shot));
      setSceneIssues([]);
    }
    return result;
  }, [history, selectedShot]);

  const ttsShot = useCallback(
    async (voice?: string) => {
      if (!selectedShot) return;
      const saved = await api.ttsShot(selectedShot.id, voice);
      history.set((list) => list.map((s) => (s.id === saved.id ? { ...s, ...saved } : s)));
      synced.current.set(saved.id, JSON.stringify(saved));
    },
    [history, selectedShot],
  );

  // 渲染（或从缓存取）当前分镜的 Manim 片段：保存后的分镜替换本地版本，并视为已同步。
  const renderMedia = useCallback(async () => {
    if (!selectedShot) return;
    const saved = await api.renderShotMedia(selectedShot.id);
    history.set((list) => list.map((s) => (s.id === saved.id ? { ...s, ...saved } : s)));
    synced.current.set(saved.id, JSON.stringify(saved));
    setSceneIssues([]);
  }, [history, selectedShot]);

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
      <Shell>
        <main className="mx-auto max-w-3xl px-6 py-10">
          <Alert>{loadError}</Alert>
          <Link href="/" className="mt-4 inline-flex items-center gap-2 text-sm text-accent-ink hover:underline">
            <Icon name="back" size={16} /> 返回工作台
          </Link>
        </main>
      </Shell>
    );
  }

  if (!project) {
    return (
      <Shell>
        <div className="flex h-screen items-center justify-center text-muted">
          <Spinner className="h-6 w-6" />
        </div>
      </Shell>
    );
  }

  return (
    <Shell>
      <div className="flex h-screen flex-col">
      <header className="flex min-h-[65px] flex-wrap items-center gap-2 border-b border-line px-4 sm:px-7 xl:px-9">
        <SidebarMenuButton />
        <Link href="/" className={iconButton} aria-label="返回工作台" title="返回工作台">
          <Icon name="back" />
        </Link>
        <div className="flex min-w-0 items-center gap-2 text-sm font-semibold">
          <Icon name="film" />
          <span>编辑器</span>
          <Icon name="right" size={14} className="text-muted" />
          <span className="truncate text-muted">{project.name}</span>
        </div>
        <Badge status={project.status} className="ml-1" />
        <span className="rounded bg-hover px-1.5 py-0.5 text-[11px] text-muted">
          {project.llm_provider === "mock" ? "Mock 导演" : "AI 导演"}
        </span>
        <div className="ml-auto flex flex-wrap items-center gap-1.5">
          {saveState === "saving" ? <span className="text-xs text-muted">保存中…</span> : null}
          {saveState === "saved" ? <span className="text-xs text-success/80">已保存</span> : null}
          <Button size="sm" variant="ghost" onClick={history.undo} disabled={!history.canUndo || !!busy} title="撤销 (⌘Z)" aria-label="撤销">
            ↶
          </Button>
          <Button size="sm" variant="ghost" onClick={history.redo} disabled={!history.canRedo || !!busy} title="重做 (⇧⌘Z)" aria-label="重做">
            ↷
          </Button>
          <span className="mx-1 h-5 w-px bg-line" />
          <Button size="sm" variant="ghost" onClick={() => setShowPlan((v) => !v)}>
            策划
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setShowStyle((v) => !v)}>
            样式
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
            <Icon name="upload" size={15} />
            导出 MP4
          </Button>
        </div>
      </header>

      {showStyle ? (
        <div className="flex flex-wrap items-center gap-2 border-b border-line bg-panel px-4 py-2 text-xs sm:px-7 xl:px-9">
          <span className="text-muted">配色</span>
          <Select
            className="w-28"
            value={project.style_preset?.palette ?? "emerald"}
            onChange={(event) => updateStyle({ palette: event.target.value as StylePalette })}
          >
            {PALETTE_NAMES.map((name) => (
              <option key={name} value={name}>
                {DESIGN_TOKENS.palettes[name].label}
              </option>
            ))}
          </Select>
          <span className="ml-2 text-muted">字号</span>
          <Select
            className="w-28"
            value={String(project.style_preset?.fontScale ?? 1)}
            onChange={(event) => updateStyle({ fontScale: Number(event.target.value) })}
          >
            <option value="0.9">紧凑 0.9</option>
            <option value="1">标准 1.0</option>
            <option value="1.1">放大 1.1</option>
          </Select>
          <span className="ml-2 text-muted">动效</span>
          <Select
            className="w-28"
            value={project.style_preset?.motion ?? "normal"}
            onChange={(event) => updateStyle({ motion: event.target.value as MotionType })}
          >
            <option value="calm">舒缓</option>
            <option value="normal">标准</option>
            <option value="energetic">轻快</option>
          </Select>
          <span className="text-muted/70">
            重新生成分镜场景时自动应用；点击「应用到全部分镜」让已有场景跟随：配色即时生效，字号与动效会重新物化布局场景。
          </span>
          <Button
            size="sm"
            loading={busy === "应用样式"}
            disabled={!!busy}
            onClick={() =>
              run("应用样式", async () => {
                const detail = await api.applyStyle(projectId);
                applyDetail(detail, selectedShotId);
              })
            }
          >
            应用到全部分镜
          </Button>
        </div>
      ) : null}

      {error ? (
        <div className="px-4 pt-3 sm:px-7 xl:px-9">
          <Alert>
            <pre className="whitespace-pre-wrap font-sans">{error}</pre>
          </Alert>
        </div>
      ) : null}

      {job ? (
        <div className="flex flex-wrap items-center gap-3 px-4 pt-3 text-xs sm:px-7 xl:px-9">
          {job.status === "succeeded" ? (
            <>
              <Badge status="succeeded" />
              <a href={api.downloadUrl(job.id)} className="inline-flex items-center gap-1 text-success underline">
                <Icon name="upload" size={14} />
                下载 MP4
              </a>
              <button type="button" className={iconButton} onClick={() => setJob(null)} aria-label="关闭">
                <Icon name="close" size={15} />
              </button>
            </>
          ) : job.status === "failed" ? (
            <>
              <Badge status="failed" />
              <span className="text-danger">{job.error}</span>
              <button type="button" className={iconButton} onClick={() => setJob(null)} aria-label="关闭">
                <Icon name="close" size={15} />
              </button>
            </>
          ) : (
            <>
              <Badge status={job.status} />
              <ProgressBar value={job.progress} className="max-w-xs" />
              <span className="text-muted">{job.current_step}</span>
            </>
          )}
        </div>
      ) : null}

      <div className="grid min-h-0 flex-1 grid-cols-1 gap-3 p-4 xl:grid-cols-[280px_minmax(0,1fr)_360px]">
        <aside className="flex min-h-0 flex-col gap-3">
          {showPlan && project.plan ? (
            <div className="max-h-[40%] overflow-y-auto rounded-xl border border-line bg-panel p-3 text-xs">
              <div className="mb-1 flex items-center gap-1.5 font-medium text-ink">
                <Icon name="sparkle" size={13} className="text-accent-ink" />
                {project.plan.title}
              </div>
              <ul className="list-disc pl-4 text-muted">
                {project.plan.core_points.map((point, i) => (
                  <li key={i}>{point}</li>
                ))}
              </ul>
              <div className="mt-2 space-y-1">
                {project.plan.outline.map((section, i) => (
                  <div key={i}>
                    <span className="text-ink/80">{section.title}</span>
                    <span className="text-muted"> — {section.goal}</span>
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
            onApplyLayout={applyLayout}
            onChangeElementProps={changeElementProps}
            onDeleteElement={deleteElement}
            onChangeAnimations={changeAnimations}
            onChangeSubtitles={changeSubtitles}
            onAiEdit={async (instruction) => run("AI 修改", () => aiEdit(instruction))}
            onAiRefine={async () => {
              // run 负责全局 busy 与错误提示；把结果带回给 AI 页签展示评分与问题。
              let outcome: RefineResult | null = null;
              await run("AI 优化", async () => {
                outcome = await aiRefine();
              });
              return outcome;
            }}
            onTTS={async (voice) => run("配音", () => ttsShot(voice))}
            onRenderMedia={async () => {
              run("渲染片段", () => renderMedia());
            }}
            busy={!!busy}
          />
        </aside>
      </div>
      </div>
    </Shell>
  );
}
