"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import {
  canvasOfFrame,
  expandLayout,
  mediaKeyOf,
  resizeElement as applyElementBox,
  resolveTokens,
  translateElement,
  validateLayout,
  type ElementBox as ResizeBox,
  type Point,
  type SubtitleCue,
} from "@videomaker/animation";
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
import { ApiError, api, assetUsagesOf, describeError, friendlyMessage, type ExportCheckIssue, type ReviewIssue, type ShotUpdateBody, type StartAiJobBody, type TTSOptions } from "@/lib/api";
import type { AiJob } from "@/lib/ai-job";
import {
  AI_JOB_CANCEL_LABELS,
  AI_JOB_RUNNING_LABELS,
  CONNECTION_LOST_NOTICE,
  aiJobRowStepLabel,
  formatElapsed,
  isJobActive,
  refineOutcome,
  refineOutcomeBanner,
  remainingStoryboardCount,
  storyboardOutcome,
  storyboardTerminalNotice,
  ttsOutcome,
  ttsTerminalNotice,
} from "@/lib/ai-job";
import { renderStepLabel } from "@/lib/job-labels";
import { useJobPolling } from "./use-job-polling";
import { assetElement, type ElementBox } from "@/lib/assets";
import { splitSentences } from "@/lib/shots";
import { LAYER_LABELS, reorderElement as reorder, type LayerAction } from "@/lib/elements";
import { useHistory, useUndoShortcuts, type HistoryNavigation } from "@/lib/history";
import type { Asset, Project, ProjectDetail, RenderJob, Shot, SubtitleStyleData } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Alert, Badge, Button, ProgressBar, Select, Spinner, iconButton } from "@/components/ui";
import { Icon } from "@/components/icon";
import { Shell, SidebarMenuButton } from "@/components/shell";
import { AssetsPanel, type AssetUpload } from "./assets-panel";
import { ComponentDialog } from "./component-dialog";
import { MusicDialog } from "./music-dialog";
import { ExportChecksDialog } from "./export-checks-dialog";
import { ReviewDialog } from "./review-dialog";
import { PublishPanel } from "./publish-panel";
import { PlanDialog, PlanSummary } from "./plan-dialog";
import { SplitShotDialog } from "./split-shot-dialog";
import { Inspector, type ShotActions } from "./inspector";
import { ScenePlayer } from "./scene-player";
import { ShotList } from "./shot-list";

type ShotPatch = Partial<
  Pick<
    Shot,
    "title" | "narration" | "visual" | "key_message" | "transition" | "duration" | "scene" | "layout" | "locked_elements" | "subtitles"
  >
> &
  Pick<ShotUpdateBody, "history_action" | "history_label">;

type SaveState = "idle" | "saving" | "saved" | "error";

/** 左栏在分镜列表、素材面板与策划摘要之间切换。 */
type SidebarTab = "shots" | "assets" | "plan" | "publish";

/** 操作历史里的说明：按这次改动涉及的字段给出可读的名字。 */
const LAYOUT_LABELS: Record<string, string> = {
  hero_statement: "核心结论",
  curve_annotation: "曲线注释",
  bar_comparison: "柱状对比",
  pipeline: "流程",
  token_attention: "注意力",
};

function labelForPatch(patch: ShotPatch): string {
  const labels: string[] = [];
  if (patch.title !== undefined) labels.push("标题");
  if (patch.narration !== undefined) labels.push("旁白");
  if (patch.visual !== undefined) labels.push("画面描述");
  if (patch.key_message !== undefined) labels.push("核心知识点");
  if (patch.transition !== undefined) labels.push("转场");
  if (patch.duration !== undefined) labels.push("时长");
  if (patch.subtitles !== undefined) labels.push("字幕");
  if (patch.layout !== undefined && patch.scene === undefined) labels.push("布局");
  return labels.length > 0 ? `修改${labels.join("、")}` : "编辑分镜";
}

/** 图片素材当封面时用的地址：缩略图优先，没有缩略图就是原图。 */
function assetCoverUrl(asset: Asset): string {
  return asset.thumb_url ?? `/api/media/${mediaKeyOf(asset.src)}`;
}

/** 分镜的全量可编辑字段。navigation 是这次保存来自撤销 / 重做 / 跳转时的说明；普通编辑显式不带，会覆盖防抖窗口里残留的那条。 */
function shotPatch(shot: Shot, navigation: HistoryNavigation | null = null): ShotPatch {
  return {
    title: shot.title,
    narration: shot.narration,
    visual: shot.visual,
    key_message: shot.key_message,
    transition: shot.transition,
    duration: shot.duration,
    scene: shot.scene,
    layout: shot.layout,
    locked_elements: shot.locked_elements,
    subtitles: shot.subtitles,
    history_action: navigation?.action,
    history_label: navigation?.label,
  };
}

/**
 * 自动保存成功后合入服务端返回的分镜：场景已被规范化并回填媒体，版本号也更新了
 * （历史面板靠它标出「当前」版本）。提交之后没有新的本地编辑时以服务端为准；
 * 保存期间又编辑过则只带上版本号等元数据，不覆盖用户的改动。
 */
function mergeSavedShot(local: Shot | undefined, saved: Shot, submitted: string): Shot {
  if (!local || JSON.stringify(local) === submitted) return saved;
  return {
    ...local,
    scene_version: saved.scene_version,
    dsl_status: saved.dsl_status,
    dsl_errors: saved.dsl_errors,
    updated_at: saved.updated_at,
  };
}

/**
 * 顶栏的 AI 任务行（设计 §8 / Part B §6.1，结构按 kind 泛化）：
 * Badge / 进度条 / 步骤文案 / 已耗时 / 取消。ai_refine 的步骤文案带目标镜头标题
 * （「AI 优化「标题」：第 1 轮复评 · 当前最高 80 分」），标题由工作台从分镜列表取。
 * 已耗时取轮询的 elapsed_seconds，两次轮询之间本地每秒自增。
 */
function AiJobRow({
  state,
  targetTitle,
  cancelling,
  connectionLost,
  onCancel,
}: {
  state: { job: AiJob; anchor: number };
  targetTitle: string | null;
  cancelling: boolean;
  connectionLost: boolean;
  onCancel: () => void;
}) {
  const { job, anchor } = state;
  // 本地秒针：锚点是收到这次响应的时刻，之后每秒 +1，下一次轮询到达时重新对表。
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  const elapsed = job.elapsed_seconds + Math.max(0, (now - anchor) / 1000);
  const cancellingNow = cancelling || job.cancel_requested;
  return (
    <div className="flex flex-wrap items-center gap-3 px-4 pt-3 text-xs sm:px-7 xl:px-9">
      <Badge status={job.status === "pending" ? "pending" : "running"} label={job.status === "pending" ? "排队中" : AI_JOB_RUNNING_LABELS[job.kind]} />
      <ProgressBar value={job.progress} className="max-w-xs" />
      <span className="font-mono text-muted">
        {job.done}/{job.total}
      </span>
      <span className="text-muted">{aiJobRowStepLabel(job, targetTitle)}</span>
      <span className="font-mono text-muted">已耗时 {formatElapsed(elapsed)}</span>
      {connectionLost ? <span className="text-warning">{CONNECTION_LOST_NOTICE}</span> : null}
      {cancellingNow ? (
        <Button size="sm" disabled title="已请求取消，等任务结束">
          正在取消…
        </Button>
      ) : (
        <Button size="sm" onClick={onCancel}>
          {AI_JOB_CANCEL_LABELS[job.kind]}
        </Button>
      )}
    </div>
  );
}

export function Workbench({ projectId }: { projectId: string }) {
  const [project, setProject] = useState<ProjectDetail | null>(null);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [busy, setBusy] = useState<string | null>(null);
  // 存原始错误对象：friendlyMessage 按 ApiError 的状态码命中（429 / 5xx），先 descried 成字符串就丢了状态。
  const [error, setError] = useState<unknown>(null);
  // 中性提示（如「已另存为模板」）、部分成功的警示与失败原因共用一个槽位：与错误横幅分开，tone 决定配色。
  // source 标记提示的来源（如 "tts-job"）：后续同类操作成功时只清自己的提示，不碰别处刚设的。
  const [notice, setNoticeState] = useState<{ text: string; tone: "success" | "warning" | "error"; source?: string } | null>(null);
  const setNotice = useCallback(
    (text: string, tone: "success" | "warning" | "error" = "success", source?: string) => setNoticeState({ text, tone, source }),
    [],
  );
  const [componentOpen, setComponentOpen] = useState(false);
  const componentImportRef = useRef<HTMLInputElement>(null);
  const importComponentPackage = async (file: File | undefined) => {
    if (!file) return;
    try {
      const packageData = JSON.parse(await file.text()) as { key?: string };
      const result = await api.importComponentPackage(packageData);
      setNotice(
        result.audit_pass
          ? `组件 ${result.key} 已导入并通过契约检查（工作区未提交，评审后随仓库提交）`
          : `组件 ${result.key} 导入后未通过契约检查：${result.audit ?? ""}`,
        result.audit_pass ? "success" : "warning",
      );
    } catch (err) {
      setError(err);
    }
  };
  const [selectedShotId, setSelectedShotId] = useState<string | null>(null);
  const [selectedElementId, setSelectedElementId] = useState<string | null>(null);
  const [sceneIssues, setSceneIssues] = useState<SceneIssue[]>([]);
  // true：Scene 结构校验失败，这次修改没有应用；false：只是布局提示（重叠、出安全区……），修改已保存。
  const [sceneIssuesBlocking, setSceneIssuesBlocking] = useState(false);
  const [job, setJob] = useState<RenderJob | null>(null);
  const [saveState, setSaveState] = useState<SaveState>("idle");
  const [planOpen, setPlanOpen] = useState(false);
  // 拆分镜头的对话框（PRD §5.2.4）：对当前选中的分镜操作。
  const [splitOpen, setSplitOpen] = useState(false);
  const [showStyle, setShowStyle] = useState(false);
  // 素材库（项目级）。上传不占用全局 busy：大文件要传一会儿，期间照样能编辑分镜。
  const [sidebarTab, setSidebarTab] = useState<SidebarTab>("shots");
  // null = 还没加载过（面板显示加载中）；之后刷新时保留旧列表，直到新列表到达。
  const [assets, setAssets] = useState<Asset[] | null>(null);
  const [uploads, setUploads] = useState<AssetUpload[]>([]);
  const [uploadError, setUploadError] = useState<string | null>(null);

  const history = useHistory<Shot[]>([]);
  const shots = history.present;
  const synced = useRef(new Map<string, string>());
  const pending = useRef(new Map<string, { timer: ReturnType<typeof setTimeout>; patch: ShotPatch; snapshot: string }>());
  // AI 任务（长任务机制，设计 §4/§8）：anchor 是收到这次轮询响应的本机时间，已耗时在两次轮询之间本地自增。
  const [aiJobState, setAiJobState] = useState<{ job: AiJob; anchor: number } | null>(null);
  const aiJob = aiJobState?.job ?? null;
  // 取消确认后到终态前：按钮停在「正在取消…」并禁用。
  const [cancellingJob, setCancellingJob] = useState(false);
  // 进页面时「没见过」的终态只提示一次：处理过的终态任务 id 记在这里（组件生命周期内）。
  const seenTerminalJobs = useRef(new Set<string>());
  // 本项目最近一条 ai_refine 任务（进行中或带终态结果，Part B §6.2）：AI 页签的状态与
  // 结果都从它读，不再按 shot.id 键控——切走镜头再切回仍在；其他 kind 的任务不打掉它。
  const [refineJob, setRefineJob] = useState<AiJob | null>(null);
  const trackRefineJob = useCallback((job: AiJob) => {
    if (job.kind === "ai_refine") setRefineJob(job);
  }, []);
  const jobActive = isJobActive(aiJob);
  // 同项目写操作的锁（设计 §7）：run()/busy 照旧管同步短操作，jobActive 把后台任务也算进来。
  const lock = busy !== null || jobActive;
  // 生成期间禁止撤销 / 重做（设计 §7）：任务手里的镜头快照会被历史跳转打乱。
  // history 对象每渲染都是新的：走 ref 保持回调稳定，快捷键监听只订阅一次。
  const historyRef = useRef(history);
  useEffect(() => {
    historyRef.current = history;
  }, [history]);
  const jobActiveRef = useRef(jobActive);
  useEffect(() => {
    jobActiveRef.current = jobActive;
  }, [jobActive]);
  const undoIfIdle = useCallback(() => {
    if (!jobActiveRef.current) historyRef.current.undo();
  }, []);
  const redoIfIdle = useCallback(() => {
    if (!jobActiveRef.current) historyRef.current.redo();
  }, []);
  useUndoShortcuts(undoIfIdle, redoIfIdle);

  /** 把后端返回的分镜视为已同步：之后的自动保存不会把它再原样提交一遍。 */
  const syncShot = useCallback((shot: Shot) => {
    synced.current.set(shot.id, JSON.stringify(shot));
    setSceneIssues([]);
  }, []);

  const markSynced = useCallback((list: Shot[]) => {
    synced.current = new Map(list.map((shot) => [shot.id, JSON.stringify(shot)]));
  }, []);

  const applyDetail = useCallback(
    (detail: ProjectDetail, selectShotId?: string | null) => {
      setProject(detail);
      // 字幕样式合并的基线跟着服务器走（排队中的请求完成后在这里同步）。
      subtitleStyleRef.current = detail.subtitle_style ?? {};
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
      .catch((err: unknown) => setLoadError(err));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId]);

  const refreshAssets = useCallback(async () => {
    const list = await api.listAssets(projectId);
    setAssets(list);
    return list;
  }, [projectId]);

  useEffect(() => {
    let cancelled = false;
    api
      .listAssets(projectId)
      .then((list) => {
        if (!cancelled) setAssets(list);
      })
      .catch((err: unknown) => setError(err));
    return () => {
      cancelled = true;
    };
  }, [projectId]);

  // 任意来源（编辑、撤销、重做）导致的分镜变化都通过这里自动保存。
  const { replace, pendingNavigation, clearNavigation } = history;
  // 保存回调发生在之后的异步时刻：从 ref 取提交那一刻的本地分镜，判断保存期间有没有新的编辑。
  const shotsRef = useRef(shots);
  useEffect(() => {
    shotsRef.current = shots;
  }, [shots]);
  const selectedShotIdRef = useRef(selectedShotId);
  useEffect(() => {
    selectedShotIdRef.current = selectedShotId;
  }, [selectedShotId]);
  // 保存失败时把错误抛给调用方：防抖路径在定时器里吞掉（只展示），flush 路径向上传播（阻止发起任务）。
  const saveNow = useCallback(
    (shotId: string, patch: ShotPatch, snapshot: string) =>
      api
        .updateShot(shotId, patch)
        .then((saved) => {
          const next = mergeSavedShot(shotsRef.current.find((item) => item.id === shotId), saved, snapshot);
          replace((list) => list.map((item) => (item.id === shotId ? next : item)));
          synced.current.set(shotId, JSON.stringify(next));
          setSaveState("saved");
        })
        .catch((err: unknown) => {
          setSaveState("error");
          setError(err);
          throw err;
        }),
    [replace],
  );
  /**
   * 发起 AI 任务前把还在防抖窗口里的改动立刻落库：任务按开始时的文案快照生成，
   * 必须等 PATCH 落库后再发起，否则 runner 读到的还是旧文案。返回 Promise.all，
   * 任一保存失败即拒绝（调用方不发起）。
   */
  const flushPendingSaves = useCallback(() => {
    const writes: Promise<unknown>[] = [];
    pending.current.forEach((entry, shotId) => {
      clearTimeout(entry.timer);
      pending.current.delete(shotId);
      writes.push(saveNow(shotId, entry.patch, entry.snapshot));
    });
    return Promise.all(writes);
  }, [saveNow]);
  const scheduleSave = useCallback(
    (shotId: string, patch: ShotPatch, snapshot: string, delay = 600) => {
      const entry = pending.current.get(shotId);
      // 同一份内容已经在排队：不重新调度。否则 effect 的其它依赖变化（例如清掉导航说明）会用
      // 不带 history_action 的 patch 覆盖掉排队中的那次保存。
      if (entry?.snapshot === snapshot) return;
      if (entry) clearTimeout(entry.timer);
      const merged = { ...(entry?.patch ?? {}), ...patch };
      const timer = setTimeout(() => {
        pending.current.delete(shotId);
        // 防抖路径的失败已经在 saveNow 里展示，这里不往上抛（没有调用方接）。
        saveNow(shotId, merged, snapshot).catch(() => {});
      }, delay);
      pending.current.set(shotId, { timer, patch: merged, snapshot });
      setSaveState("saving");
    },
    [saveNow],
  );

  useEffect(() => {
    // 生成期间检查器与画布只读、自动保存停用（设计 §7 新增禁用）：发起任务前已 flush 过，
    // 之后不应再有本地改动触发保存。
    if (jobActive) return;
    if (shots.length === 0) return;
    let navigation: HistoryNavigation | null = pendingNavigation;
    for (const shot of shots) {
      const snapshot = JSON.stringify(shot);
      if (synced.current.get(shot.id) !== snapshot) {
        scheduleSave(shot.id, shotPatch(shot, navigation), snapshot);
        navigation = null;
      }
    }
    if (pendingNavigation) clearNavigation();
  }, [shots, scheduleSave, pendingNavigation, clearNavigation, jobActive]);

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
        .catch((err: unknown) => setError(err));
    }, 2000);
    return () => clearInterval(timer);
  }, [job]);



  const selectedShot = useMemo(() => shots.find((s) => s.id === selectedShotId) ?? shots[0] ?? null, [shots, selectedShotId]);
  // 项目的画布由输出比例决定（竖屏 1080×1920、横屏 1920×1080）：新场景、插入素材与预览占位都按它来。
  const projectRatio = project?.aspect_ratio;
  const projectCanvas = useMemo(() => canvasOfFrame(DESIGN_TOKENS, projectRatio), [projectRatio]);

  const run = useCallback(
    async (label: string, task: () => Promise<void>) => {
      setBusy(label);
      setError(null);
      try {
        await task();
      } catch (err) {
        setError(err);
      } finally {
        setBusy(null);
      }
    },
    [],
  );

  const patchShot = useCallback(
    (patch: ShotPatch) => {
      if (!selectedShot) return;
      history.set((list) => list.map((s) => (s.id === selectedShot.id ? { ...s, ...patch } : s)), labelForPatch(patch));
    },
    [history, selectedShot],
  );

  const commitScene = useCallback(
    (scene: Scene, label = "编辑场景") => {
      if (!selectedShot) return;
      history.set(
        (list) => list.map((s) => (s.id === selectedShot.id ? { ...s, scene, dsl_status: "ok" as const, dsl_errors: null } : s)),
        label,
      );
    },
    [history, selectedShot],
  );

  const mutateScene = useCallback(
    (mutate: (scene: Scene) => unknown, label?: string) => {
      if (!selectedShot?.scene) return;
      const candidate = mutate(selectedShot.scene);
      const result = parseScene(candidate);
      if (!result.success) {
        setSceneIssuesBlocking(true);
        setSceneIssues(result.issues);
        return;
      }
      // 结构校验通过后，再跑一遍布局 lint（安全区 / 重叠 / 文本溢出 / 对比度）。
      // 这里只提示不阻塞：用户仍可保存，渲染前 SceneRenderer 还会做安全区钳制。
      setSceneIssuesBlocking(false);
      setSceneIssues(validateLayout(result.data));
      commitScene(result.data, label);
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
        // 画布取项目的输出比例；背景跟随设计令牌，而不是写死的色值。
        canvas: { ...projectCanvas, background: "background" },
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
      history.set(
        (list) =>
          list.map((s) =>
            s.id === selectedShot.id
              ? { ...s, scene: result.data, layout, dsl_status: "ok" as const, dsl_errors: null }
              : s,
          ),
        `切换布局：${LAYOUT_LABELS[layout.archetype] ?? layout.archetype}`,
      );
    },
    [history, projectCanvas, selectedShot],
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
      api.updateProject(projectId, { style_preset: next }).catch((err: unknown) => setError(err));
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

  // 画布缩放：角柄拖完才提交最终的位置与尺寸，同样一步一条撤销记录。
  const resizeElement = useCallback(
    (elementId: string, box: ResizeBox) => {
      mutateScene((scene) => applyElementBox(scene as Scene, elementId, box));
    },
    [mutateScene],
  );

  // 层级：只挪这一个元素，其余元素的相对顺序不变。
  const reorderElement = useCallback(
    (elementId: string, action: LayerAction) => {
      mutateScene((scene) => ({ ...scene, elements: reorder(scene.elements, elementId, action) }), `${LAYER_LABELS[action]}：${elementId}`);
    },
    [mutateScene],
  );

  const aiEdit = useCallback(
    async (instruction: string) => {
      if (!selectedShot) return;
      try {
        const saved = await api.aiEditShot(selectedShot.id, instruction);
        history.set(
          (list) => list.map((s) => (s.id === saved.id ? { ...s, ...saved } : s)),
          `AI 修改：${instruction.length > 24 ? `${instruction.slice(0, 24)}…` : instruction}`,
        );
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
    async (options?: TTSOptions) => {
      if (!selectedShot) return;
      const saved = await api.ttsShot(selectedShot.id, options);
      history.set((list) => list.map((s) => (s.id === saved.id ? { ...s, ...saved } : s)), "重新配音");
      synced.current.set(saved.id, JSON.stringify(saved));
    },
    [history, selectedShot],
  );

  // 渲染（或从缓存取）当前分镜的 Manim 片段：保存后的分镜替换本地版本，并视为已同步。
  const renderMedia = useCallback(async () => {
    if (!selectedShot) return;
    const saved = await api.renderShotMedia(selectedShot.id);
    history.set((list) => list.map((s) => (s.id === saved.id ? { ...s, ...saved } : s)), "渲染片段");
    syncShot(saved);
  }, [history, selectedShot, syncShot]);

  // 恢复到某个版本快照：后端已记一条「恢复版本」，这里作为一步可撤销的操作进入会话历史。
  const restoreVersion = useCallback(
    async (version: number) => {
      if (!selectedShot) throw new Error("请先选择一个分镜");
      const saved = await api.restoreShotVersion(selectedShot.id, version);
      history.set((list) => list.map((s) => (s.id === saved.id ? { ...s, ...saved } : s)), `恢复到 v${version}`);
      syncShot(saved);
    },
    [history, selectedShot, syncShot],
  );

  const refresh = useCallback(async () => {
    const detail = await api.getProject(projectId);
    applyDetail(detail, selectedShotId);
  }, [applyDetail, projectId, selectedShotId]);

  // 素材库（PRD §5）：上传按文件逐个排队，带进度；成功一个就出现在列表里，失败的原因留在面板上。
  const uploadAssets = useCallback(
    async (files: File[]) => {
      setUploadError(null);
      for (const file of files) {
        // 传满 100% 后服务端还要探测、生成缩略图：进度条停在 100% 直到请求返回，别提前消失让人以为失败了。
        const track = (progress: number) =>
          setUploads((list) => [...list.filter((item) => item.name !== file.name), { name: file.name, progress }]);
        track(0);
        try {
          const created = await api.uploadAsset(projectId, file, track);
          setAssets((list) => [...(list ?? []), created]);
        } catch (err: unknown) {
          setUploadError(`${file.name}：${describeError(err)}`);
        } finally {
          setUploads((list) => list.filter((item) => item.name !== file.name));
        }
      }
    },
    [projectId],
  );

  // 插入画布 = 往当前分镜的场景追加一个 image / video 元素，算一步可撤销的操作；随后的自动保存把它落库。
  const insertAsset = useCallback(
    (asset: Asset) => {
      if (!selectedShot?.scene) {
        setError("请先选择或新增一个分镜，再把素材插入它的画布");
        return;
      }
      const { canvas, elements } = selectedShot.scene;
      // 放置时避开场景里已有的元素（箭头没有包围盒，不参与）。
      const boxes: ElementBox[] = [];
      for (const item of elements) {
        const props = item.props as Record<string, unknown>;
        const { x, y, width, height } = props;
        if ([x, y, width, height].every((value) => typeof value === "number")) {
          boxes.push({ id: item.id, x: x as number, y: y as number, width: width as number, height: height as number });
        }
      }
      // 安全区随场景的画幅走（竖屏 / 横屏各有一套）。
      const { element, placement } = assetElement(asset, { ...canvas, safeArea: resolveTokens(undefined, canvas).safeArea }, boxes);
      mutateScene(
        (scene: Scene) => ({ ...scene, elements: [...scene.elements, element] }),
        `插入素材：${asset.name}`,
      );
      // 版式排得满时素材只能缩着放、或者叠在内容上：说清楚原因和接下来怎么调，而不是让人对着一小张图发愣。
      // 用函数式更新接在 mutateScene 算出的布局提示后面（同一次事件里先后入队，顺序有保证）。
      const notice =
        placement === "shrunk"
          ? `当前版式留给素材的空间较小，已按能放下的最大尺寸放置（高 ${element.props.height}）。可以拖动放大，或先在「布局」里调整版式再插入。`
          : placement === "overlay"
            ? "当前版式没有足够的留白，素材叠放在画布中央，可能盖住标题或说明。可以拖动、缩放素材，或先在「布局」里换一个留白更多的版式。"
            : null;
      if (notice) {
        setSceneIssues((current) => [...current, { path: `elements[${elements.length}]`, message: notice }]);
      }
      setSelectedElementId(element.id);
      setSidebarTab("shots");
    },
    [mutateScene, selectedShot],
  );

  const setAssetCover = useCallback(async (asset: Asset) => {
    try {
      const saved = await api.setAssetCover(asset.id);
      setProject((prev) => (prev ? { ...prev, cover_url: saved.cover_url } : prev));
    } catch (err: unknown) {
      setError(err);
    }
  }, []);

  const deleteAsset = useCallback(
    async (asset: Asset) => {
      if (!window.confirm(`删除素材「${asset.name}」？引用它的分镜需要先替换来源。`)) return;
      try {
        await api.deleteAsset(asset.id);
        await refreshAssets();
        setProject((prev) => (prev && prev.cover_url === assetCoverUrl(asset) ? { ...prev, cover_url: null } : prev));
      } catch (err: unknown) {
        // 仍被引用（409）：直接带用户去第一个引用它的分镜，在那里换掉或删掉那个元素。
        const usages = assetUsagesOf(err);
        if (usages && usages.length > 0) {
          setSelectedShotId(usages[0].id);
          setSelectedElementId(null);
          setSidebarTab("shots");
        }
        setError(err);
      }
    },
    [refreshAssets],
  );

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
    history.set(next, "调整分镜顺序");
    api.reorderShots(projectId, next.map((s) => s.id)).catch((err: unknown) => setError(err));
  };

  /** 复制镜头：副本紧跟在原镜头后面，选中它方便接着改。 */
  const duplicateShot = (shotId: string) =>
    run("复制镜头", async () => {
      const detail = await api.duplicateShot(shotId);
      const index = detail.shots.findIndex((s) => s.id === shotId);
      applyDetail(detail, detail.shots[index + 1]?.id ?? shotId);
    });

  const splitShot = (parts: string[]) =>
    run("拆分镜头", async () => {
      if (!selectedShot) return;
      const detail = await api.splitShot(selectedShot.id, parts);
      setSplitOpen(false);
      applyDetail(detail, selectedShot.id);
    });

  /** 与下一镜合并：只能是相邻的两个，所以直接在列表里取下一个。 */
  const mergeWithNext = (shotId: string) => {
    const index = shots.findIndex((s) => s.id === shotId);
    const next = shots[index + 1];
    if (!next) return;
    const title = next.title || "未命名分镜";
    if (!window.confirm(`与下一镜「${title}」合并？这一镜的场景保留，两镜的旁白与画面描述并进来，配音需要重新生成。`)) return;
    run("合并镜头", async () => {
      const detail = await api.mergeShots(projectId, [shotId, next.id]);
      applyDetail(detail, shotId);
    });
  };

  // 只换这一镜的场景：作为一步可撤销的操作进入会话历史，上一版也在服务端的版本快照里。
  const regenerateShot = useCallback(async () => {
    if (!selectedShot) return;
    const saved = await api.regenerateShot(selectedShot.id);
    history.set((list) => list.map((s) => (s.id === saved.id ? { ...s, ...saved } : s)), "重新生成场景");
    syncShot(saved);
  }, [history, selectedShot, syncShot]);

  /** 策划生成或保存之后：合入服务端返回的项目字段，分镜以工作台为准。 */
  const mergeProject = useCallback(
    (next: Project) => setProject((prev) => (prev ? { ...prev, ...next, shots: prev.shots } : prev)),
    [],
  );

  // 字幕样式是项目级设置（PRD §5.7.2）：改完立刻反映到预览（成片在导出时从项目读取）。
  // 样式编辑器的每次改动只带被改的字段，这里排队合并到项目上已保存的值：
  // 连续快速改多个字段时，每个请求都基于服务器最新值，不会互相覆盖（patch 为空对象 = 整体恢复默认）。
  const subtitleStyleRef = useRef<SubtitleStyleData>({});
  // 背景音乐设置弹窗（PRD §5.7.3）：时间轴音乐轨点击打开；素材页签「设为背景音乐」会带上预选的素材。
  const [musicOpen, setMusicOpen] = useState(false);
  const [musicPreselect, setMusicPreselect] = useState<string | null>(null);
  // 导出前检查（PRD §5.8.4）：点导出先跑检查，有问题弹窗列出来再决定。
  const [checkState, setCheckState] = useState<{ issues: ExportCheckIssue[]; errors: number } | null>(null);
  // 技术内容审核（PRD §5.2.5）：生成分镜被 error 级问题阻塞时弹出分级清单，确认忽略才放行。
  const [reviewIssues, setReviewIssues] = useState<ReviewIssue[] | null>(null);
  // 单独渲染当前分镜（PRD §5.8.2 场景预览）：得到可播放 / 下载的片段地址。
  const [shotClip, setShotClip] = useState<{ url: string; cached: boolean } | null>(null);
  // 同一时间只发一个字幕样式请求：上一次保存完成后才合并下一次的改动。
  const subtitleStyleChain = useRef<Promise<unknown>>(Promise.resolve());
  const patchSubtitleStyle = useCallback(
    (patch: SubtitleStyleData) => {
      if (!projectId) return;
      subtitleStyleChain.current = subtitleStyleChain.current
        .then(async () => {
          const base = Object.keys(patch).length === 0 ? {} : subtitleStyleRef.current;
          const saved = await api.updateProject(projectId, { subtitle_style: { ...base, ...patch } });
          subtitleStyleRef.current = saved.subtitle_style ?? {};
          mergeProject(saved);
        })
        .catch((error: unknown) => {
          if (error instanceof ApiError) setError(error);
          else throw error;
        });
    },
    [mergeProject, projectId],
  );

  // ---------------------------------------------------------------------------
  // AI 任务（长任务机制，设计 §4/§8）：发起 202 接管、取消、终态六分支、进页恢复。
  // ---------------------------------------------------------------------------

  const setAiJob = useCallback((job: AiJob) => setAiJobState({ job, anchor: Date.now() }), []);

  // 结果经 history.set 并入过的 ai_refine 任务（页签据此显示「可撤销」；recovery / 兜底
  // 刷新走的不是可撤销路径，不在集合里）。state 而非 ref：渲染期要按它算 refineUndoable。
  const [undoableRefineJobs, setUndoableRefineJobs] = useState<Set<string>>(() => new Set<string>());

  /** 本地镜头自上次同步后没被改过（与 synced 快照一致）：异步刷新落地的瞬间若用户已开始
   * 新编辑（终态释放锁之后的一瞬），跳过覆盖，让自动保存走它自己的路（P3-b）。 */
  const shotUnchangedSinceSync = useCallback((id: string): boolean => {
    const local = shotsRef.current.find((s) => s.id === id);
    const snapshot = synced.current.get(id);
    return local !== undefined && snapshot !== undefined && JSON.stringify(local) === snapshot;
  }, []);

  /** 契约②兜底：取消 / 失败终态（含 recovery）按 target_shot_id 静默刷新一次目标镜头——
   * 后端补写不一定随 result 下发，前端不能想当然「原场景未变」。replace 不记撤销历史；
   * 本地已开始新编辑时跳过覆盖。 */
  const refreshRefineTargetShot = useCallback(
    (job: AiJob) => {
      const targetId = job.target_shot_id;
      if (!targetId) return;
      void api
        .getProject(projectId)
        .then((detail) => {
          if (!shotUnchangedSinceSync(targetId)) return;
          const server = detail.shots.find((s) => s.id === targetId);
          if (!server) return;
          historyRef.current.replace((list) => list.map((s) => (s.id === targetId ? { ...s, ...server } : s)));
          synced.current.set(targetId, JSON.stringify(server));
          if (selectedShotIdRef.current === targetId) setSceneIssues([]);
        })
        .catch(() => {});
    },
    [projectId, shotUnchangedSinceSync],
  );

  /**
   * ai_refine 终态（Part B §6.2 四分支）：
   * - poll 检出的 changed / partial_kept 把结果分镜并入，记一条可撤销历史「AI 优化：72 → 80 分」；
   *   result.shot 缺失（契约缺口）时按 target_shot_id 从刷新后的项目取目标镜头并入，仍是
   *   可撤销的一步（整体刷新会 reset 历史，让这条改动不可撤销）。
   * - 取消 / 失败（含 recovery、含已有采纳轮）至少按 target_shot_id 刷新一次目标镜头。
   * - 页签之外，取消 / 失败 / 中断 / 补写保留复用页签横幅文案在顶栏提示一次（任务进行中
   *   切在别的镜头也能看到失败）；changed / unchanged 由页签摘要呈现，不叠加顶栏提示。
   * recovery 不重复并入：进页面时的项目快照已含补写结果，再并会多出一条假历史。
   */
  const handleRefineTerminal = useCallback(
    (job: AiJob, source: "poll" | "recovery") => {
      const outcome = refineOutcome(job);
      if (!outcome) return;
      if (outcome.kind !== "changed" && outcome.kind !== "unchanged") {
        refreshRefineTargetShot(job);
      }
      if (source === "poll" && (outcome.kind === "changed" || outcome.kind === "partial_kept")) {
        const label = `AI 优化：${outcome.result.initial_score} → ${outcome.result.final_score} 分`;
        const raw = outcome.result.shot;
        const fromResult =
          typeof raw === "object" && raw !== null && typeof (raw as { id?: unknown }).id === "string" ? (raw as { id: string }).id : null;
        const targetId = fromResult ?? (job.target_shot_id || null);
        if (targetId !== null) {
          const applyMerged = (shot: unknown, id: string) => {
            if (!shotUnchangedSinceSync(id)) return; // 异步返回前用户已编辑该镜（P3-b）：跳过覆盖
            historyRef.current.set((list) => list.map((s) => (s.id === id ? { ...s, ...(shot as Shot) } : s)), label);
            synced.current.set(id, JSON.stringify(shot));
            if (selectedShotIdRef.current === id) setSceneIssues([]);
            setUndoableRefineJobs((prev) => {
              const next = new Set(prev);
              next.add(job.id);
              return next;
            });
          };
          if (fromResult !== null) {
            applyMerged(raw, fromResult);
            // 项目级字段（总时长、状态）静默跟随，不动分镜历史与选中。
            void api
              .getProject(projectId)
              .then((detail) => mergeProject(detail))
              .catch(() => {});
          } else {
            void api
              .getProject(projectId)
              .then((detail) => {
                const merged = detail.shots.find((s) => s.id === targetId);
                if (!merged) {
                  // 目标镜头不存在（被删）：只剩整体刷新一条路。
                  applyDetail(detail, selectedShotIdRef.current);
                  return;
                }
                applyMerged(merged, targetId);
                mergeProject(detail);
              })
              .catch(() => {});
          }
        } else {
          // 连 target_shot_id 都没有：整体刷新（数据正确，但这条改动不可撤销）。
          void api
            .getProject(projectId)
            .then((detail) => applyDetail(detail, selectedShotIdRef.current))
            .catch(() => {});
        }
      }
      const banner = refineOutcomeBanner(outcome);
      if (banner) setNotice(banner.text, banner.tone === "error" ? "error" : "warning", "ai-refine-job");
    },
    [applyDetail, mergeProject, projectId, refreshRefineTargetShot, setNotice, shotUnchangedSinceSync],
  );

  /**
   * tts 终态（Part B §6.3）：重新拉取项目，按镜并入——本地自上次同步后被改过的镜头不覆盖
   * （异步窗口保护），其余用 history.replace + markSynced（与现批量路径一致，不动撤销历史
   * 与选中）。提示：部分成功走续跑警示条（不再同时弹错误横幅）；失败只显示原因（含第几镜）；
   * 无待配镜头提示已全配；完成提示本次新配好几镜。recovery 的成功类不提示（用户在场才提示）。
   */
  const handleTtsTerminal = useCallback(
    (job: AiJob, source: "poll" | "recovery") => {
      const outcome = ttsOutcome(job);
      void api
        .getProject(projectId)
        .then((detail) => {
          const localById = new Map(shotsRef.current.map((shot) => [shot.id, shot]));
          const merged = detail.shots.map((server) => {
            const local = localById.get(server.id);
            const snapshot = synced.current.get(server.id);
            return local && snapshot !== undefined && JSON.stringify(local) !== snapshot ? local : server;
          });
          setProject((prev) => (prev ? { ...prev, ...detail, shots: merged } : { ...detail, shots: merged }));
          historyRef.current.replace(merged);
          markSynced(merged);
          if (!outcome) return;
          const after = merged.filter((shot) => shot.has_audio).length;
          // recovery：成功 / 全已配不提示（与 storyboard 同口径），其余提示一次。
          if (source === "recovery" && (outcome.kind === "voiced" || outcome.kind === "all_already")) return;
          const notice = ttsTerminalNotice(outcome, after, merged.length);
          if (notice) setNotice(notice.text, notice.tone, "tts-job");
        })
        .catch(() => {
          // 刷新失败只静默：下一轮操作会重新拉项目，别在终态上叠错误横幅。
        });
    },
    [markSynced, projectId, setNotice],
  );

  /** 终态处理：storyboard 先重新拉取项目再按六分支提示（设计 §8）；ai_refine 走自己的四分支；tts 走续跑/原因提示。同一任务只处理一次。 */
  const handleTerminalJob = useCallback(
    (job: AiJob, source: "poll" | "recovery") => {
      if (seenTerminalJobs.current.has(job.id)) return;
      seenTerminalJobs.current.add(job.id);
      setCancellingJob(false);
      if (job.kind === "ai_refine") {
        handleRefineTerminal(job, source);
        return;
      }
      if (job.kind === "tts") {
        handleTtsTerminal(job, source);
        return;
      }
      void api
        .getProject(projectId)
        .then((detail) => applyDetail(detail, selectedShotIdRef.current))
        .catch(() => {
          // 拉取失败不阻塞提示：提示文案里的计数取自任务本身。
        });
      const outcome = storyboardOutcome(job);
      if (!outcome) return;
      // recovery 只对没见过的中断 / 失败 / 取消提示一次（设计 §8）；成功类等用户在场时才提示。
      if (source === "recovery" && (outcome.kind === "all_ok" || outcome.kind === "partial")) return;
      if (outcome.kind === "review_blocked") {
        setReviewIssues(outcome.issues);
        return;
      }
      const notice = storyboardTerminalNotice(outcome);
      if (notice) setNotice(notice.text, notice.tone, "storyboard-job");
    },
    [applyDetail, handleRefineTerminal, handleTtsTerminal, projectId, setNotice],
  );

  const handleJobUpdate = useCallback(
    (job: AiJob) => {
      setAiJob(job);
      trackRefineJob(job);
      if (!isJobActive(job)) handleTerminalJob(job, "poll");
    },
    [handleTerminalJob, setAiJob, trackRefineJob],
  );

  const { connectionLost: aiJobConnectionLost } = useJobPolling({ jobId: jobActive && aiJob ? aiJob.id : null, onJob: handleJobUpdate });

  // 进页恢复（设计 §8）：任务进行中恢复进度与禁用；没见过的中断 / 失败 / 取消提示一次。
  useEffect(() => {
    let cancelled = false;
    api
      .latestAiJob(projectId)
      .then((job) => {
        if (cancelled || !job) return;
        setAiJob(job);
        trackRefineJob(job);
        if (!isJobActive(job)) handleTerminalJob(job, "recovery");
      })
      .catch(() => {
        // 恢复失败不阻塞工作台：下次轮询 / 操作时自然重试。
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId]);

  /**
   * 409 job_already_running：按返回的 job_id 接管已在跑的任务（另一端可能刚跑完，
   * 结束态走终态分支刷新与提示，别停在空状态）。
   */
  const adoptConflictingJob = useCallback(
    async (err: unknown): Promise<boolean> => {
      if (!(err instanceof ApiError) || err.status !== 409) return false;
      if (err.data.code !== "job_already_running" || typeof err.data.job_id !== "string") return false;
      const job = await api.getAiJob(err.data.job_id);
      setAiJob(job);
      trackRefineJob(job);
      if (!isJobActive(job)) handleTerminalJob(job, "recovery");
      return true;
    },
    [handleTerminalJob, setAiJob, trackRefineJob],
  );

  /** 发起 AI 任务的公共路径：先 flush 自动保存（PATCH 先于 POST），202 接管显示；
   * 409 job_already_running 时接管已有任务并返回 null（可能已结束，终态已处理）。 */
  const startAiJob = useCallback(
    async (body: StartAiJobBody): Promise<AiJob | null> => {
      // 等 PATCH 真正落库再发起：runner 按开始时的内容快照工作，不等的话会按旧文案生成。
      // 保存失败（reject）直接向上抛给 run() 的错误横幅，不发起任务。
      await flushPendingSaves();
      try {
        const job = await api.startAiJob(projectId, body);
        setAiJob(job);
        trackRefineJob(job);
        return job;
      } catch (err) {
        if (await adoptConflictingJob(err)) return null;
        throw err;
      }
    },
    [adoptConflictingJob, flushPendingSaves, projectId, setAiJob, trackRefineJob],
  );

  /** 发起 storyboard 任务。 */
  const startStoryboardJob = useCallback(
    async (options: { regenerate?: boolean; confirmReviewErrors?: boolean } = {}) => {
      await startAiJob({
        kind: "storyboard",
        ...(options.regenerate ? { regenerate: true } : {}),
        ...(options.confirmReviewErrors ? { confirm_review_errors: true } : {}),
      });
      setReviewIssues(null);
    },
    [startAiJob],
  );

  /**
   * 发起 ai_refine 任务（Part B §2.3）：目标镜头是发起时的选中镜头。202 接管后
   * 顶栏任务行与 AI 页签同时显示。
   */
  const startRefineJob = useCallback(async () => {
    const shotId = selectedShotIdRef.current;
    if (!shotId) throw new Error("请先选择一个分镜");
    const job = await startAiJob({ kind: "ai_refine", shot_id: shotId });
    // 上一单的「已保留第 x 轮优化」等提示随新任务过时：只清自己来源的，不碰别处刚设的。
    // 409 接管（job 为 null）时不清理：接管路径可能刚发了同源的终态提示，清掉就丢了。
    if (job) setNoticeState((current) => (current?.source === "ai-refine-job" ? null : current));
    return job;
  }, [startAiJob]);

  /** AI 页签「开始优化」的入口：run 负责全局 busy 与错误提示。 */
  const startRefine = useCallback(
    () =>
      run("AI 优化", async () => {
        await startRefineJob();
      }),
    [run, startRefineJob],
  );

  /**
   * 取消当前任务（设计 §8 / Part B §6.2）：confirm 后按钮停在「正在取消…」直到轮询看到
   * 终态；确认文案按 kind——ai_refine 的已采纳轮会补写保留，storyboard 的已完成镜头保留。
   */
  const cancelActiveJob = useCallback(() => {
    if (!aiJob || !isJobActive(aiJob)) return;
    const message =
      aiJob.kind === "ai_refine"
        ? "取消后已采纳的优化轮仍会保留（评分最高的版本会写回场景）。确定取消？"
        : aiJob.kind === "tts"
          ? "取消后已配好的镜头会保留，正在配的这一镜丢弃；可再点「AI 配音」续跑剩余镜头。确定取消？"
          : "取消后已生成的镜头会保留，稍后可以继续生成剩余镜头。确定取消？";
    if (!window.confirm(message)) return;
    setCancellingJob(true);
    api
      .cancelAiJob(aiJob.id)
      .then((job) => {
        setAiJob(job);
        trackRefineJob(job);
        if (!isJobActive(job)) handleTerminalJob(job, "poll");
      })
      .catch((err: unknown) => {
        setCancellingJob(false);
        setError(err);
      });
  }, [aiJob, handleTerminalJob, setAiJob, trackRefineJob]);

  const generateStoryboard = () =>
    run("生成分镜场景", async () => {
      const allOk = shots.length > 0 && shots.every((s) => s.dsl_status === "ok" && s.scene);
      if (allOk && !window.confirm("所有分镜都已有场景，重新生成会覆盖现有场景，继续？")) return;
      await startStoryboardJob({ regenerate: allOk });
    });

  const confirmReviewAndGenerate = () =>
    run("生成分镜场景", async () => {
      await startStoryboardJob({ confirmReviewErrors: true });
    });

  // 顶栏「生成分镜」按钮的文案（设计 §8）：进行中原地变「取消生成」，确认取消后停在
  // 「正在取消…」直到终态，llm_error 后变「继续生成（剩余 N 镜）」，其余回到普通发起。
  // 取消按钮在 jobActive 期间必须可点（lock 含 jobActive，对取消不适用），发起 / 继续才吃锁。
  const storyboardCancelling = cancellingJob || (jobActive && aiJob?.cancel_requested === true);
  // ai_refine 的步骤文案要带目标镜头标题（Part B §6.1）：从分镜列表按 target_shot_id 取。
  const refineTargetTitle = aiJob?.target_shot_id ? (shots.find((s) => s.id === aiJob.target_shot_id)?.title ?? null) : null;
  // 配音任务进行中正在配的那一镜（Part B §6.3 镜头卡片「配音中」，设计标注可后置、成本低就做）。
  const voicingShotId = jobActive && aiJob?.kind === "tts" ? (aiJob.shots.find((shot) => shot.status === "running")?.shot_id ?? null) : null;
  // 检查器只读提示按任务 kind 给对取消按钮的名字（旧文案写死「取消生成」，配音 / 优化期间是错位引导）。
  const inspectorReadOnlyNotice =
    jobActive && aiJob ? `AI 任务进行中，检查器暂时只读；想修改请先点顶栏的「${AI_JOB_CANCEL_LABELS[aiJob.kind]}」。` : null;
  const resumeRemaining =
    !jobActive && aiJob?.status === "failed" && (aiJob.error_code === "llm_error" || aiJob.error_code === "internal_error")
      ? remainingStoryboardCount(shots)
      : 0;

  const generatePlan = () =>
    run("生成策划", async () => {
      mergeProject(await api.generatePlan(projectId));
      setPlanOpen(true);
    });

  const generateScript = () =>
    run("生成脚本", async () => {
      if (shots.length > 0 && !window.confirm("重新生成脚本会替换当前全部分镜（含场景与配音），继续？")) return;
      applyDetail(await api.generateScript(projectId));
      // 新分镜在左栏的列表里：从策划页签点过来的人要能马上看到结果。
      setSidebarTab("shots");
    });

  // 带着视频脚本建的项目：把建项目时输入的脚本原文重新整理成分镜。
  const importScript = () =>
    run("导入分镜", async () => {
      if (shots.length > 0 && !window.confirm("按原始脚本重新整理分镜会替换当前全部分镜（含场景与配音），继续？")) return;
      applyDetail(await api.importScript(projectId));
      setSidebarTab("shots");
    });

  // 手动审核（PRD §5.2.5）：生成分镜前主动看一遍技术问题；审核结果即时计算不落库。
  const reviewScript = () =>
    run("内容审核", async () => {
      setReviewIssues((await api.reviewProject(projectId)).issues);
    });

  /** 发起配音任务（Part B §6.3）：默认 mode=missing 只配未配音镜头；终态由 handleTtsTerminal
   * 统一刷新与提示。上一单的续跑 / 失败提示随新任务过时：只清配音来源的。 */
  const generateTTS = () =>
    run("AI 配音", async () => {
      const job = await startAiJob({ kind: "tts" });
      if (job) {
        setNoticeState((current) => (current?.source === "tts-job" || current?.source === "tts" ? null : current));
      }
    });

  const exportVideo = () =>
    run("导出", async () => {
      setJob(await api.exportProject(projectId));
    });

  // 点导出先做导出前检查（PRD §5.8.4）：有问题弹窗列出，没检查到问题也弹窗确认一次。
  const startExport = () =>
    run("导出前检查", async () => {
      setCheckState(await api.exportChecks(projectId));
    });

  const renderCurrentShot = () =>
    run("渲染这一镜", async () => {
      if (!selectedShot) return;
      setShotClip(await api.renderShot(selectedShot.id));
    });

  if (loadError) {
    // 与页面内错误横幅同一套友好文案：底层异常换成一句话说明，原文进 title。
    const shown = friendlyMessage(loadError);
    return (
      <Shell>
        <main className="mx-auto max-w-3xl px-6 py-10">
          <Alert>
            <span title={shown.detail || undefined}>{shown.message}</span>
          </Alert>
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

  const selectedIndex = selectedShot ? shots.findIndex((s) => s.id === selectedShot.id) : -1;
  const shotActions: ShotActions = {
    onDuplicate: () => {
      if (selectedShot) void duplicateShot(selectedShot.id);
    },
    onSplit: () => setSplitOpen(true),
    onMergeNext: () => {
      if (selectedShot) mergeWithNext(selectedShot.id);
    },
    onRegenerate: () => void run("重新生成场景", () => regenerateShot()),
    hasNext: selectedIndex >= 0 && selectedIndex < shots.length - 1,
    canSplit: selectedShot ? splitSentences(selectedShot.narration).length >= 2 : false,
  };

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
          {project.llm_provider === "mock" ? "Mock 导演" : project.llm_provider ? "AI 导演" : "导演"}
        </span>
        <div className="ml-auto flex flex-wrap items-center gap-1.5">
          {saveState === "saving" ? <span className="text-xs text-muted">保存中…</span> : null}
          {saveState === "saved" ? <span className="text-xs text-success/80">已保存</span> : null}
          <Button size="sm" variant="ghost" onClick={history.undo} disabled={!history.canUndo || lock} title="撤销 (⌘Z)" aria-label="撤销">
            ↶
          </Button>
          <Button size="sm" variant="ghost" onClick={history.redo} disabled={!history.canRedo || lock} title="重做 (⇧⌘Z)" aria-label="重做">
            ↷
          </Button>
          <span className="mx-1 h-5 w-px bg-line" />
          <Button size="sm" variant="ghost" onClick={() => setPlanOpen(true)}>
            策划
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setShowStyle((v) => !v)}>
            样式
          </Button>
          <Button size="sm" onClick={generatePlan} loading={busy === "生成策划"} disabled={lock}>
            生成策划
          </Button>
          <Button size="sm" onClick={generateScript} loading={busy === "生成脚本"} disabled={lock}>
            生成脚本
          </Button>
          {project.source_kind === "script" ? (
            <Button size="sm" onClick={importScript} loading={busy === "导入分镜"} disabled={lock} title="按建项目时输入的脚本重新整理分镜">
              导入分镜
            </Button>
          ) : null}
          <Button
            size="sm"
            onClick={() => window.open(api.shareExportUrl(projectId), "_blank")}
            title="导出项目分享包（JSON）：分镜、场景与模板一并带走，可在另一实例导入"
          >
            分享
          </Button>
          <Button
            size="sm"
            onClick={reviewScript}
            loading={busy === "内容审核"}
            disabled={!!busy || shots.length === 0}
            title="对脚本做技术内容审核（算法概念、公式变量、执行顺序、误导表达）"
          >
            内容审核
          </Button>
          {jobActive && aiJob?.kind === "storyboard" ? (
            storyboardCancelling ? (
              <Button size="sm" disabled title="已请求取消，等任务结束">
                正在取消…
              </Button>
            ) : (
              <Button size="sm" onClick={cancelActiveJob}>
                {AI_JOB_CANCEL_LABELS.storyboard}
              </Button>
            )
          ) : (
            <Button
              size="sm"
              onClick={generateStoryboard}
              loading={busy === "生成分镜场景"}
              disabled={lock || shots.length === 0}
            >
              {resumeRemaining > 0 ? `继续生成（剩余 ${resumeRemaining} 镜）` : "生成分镜"}
            </Button>
          )}
          {jobActive && aiJob?.kind === "tts" ? (
            storyboardCancelling ? (
              <Button size="sm" disabled title="已请求取消，等任务结束">
                正在取消…
              </Button>
            ) : (
              <Button size="sm" onClick={cancelActiveJob}>
                {AI_JOB_CANCEL_LABELS.tts}
              </Button>
            )
          ) : (
            <Button size="sm" onClick={generateTTS} loading={busy === "AI 配音"} disabled={lock || shots.length === 0}>
              AI 配音
            </Button>
          )}
          <Button size="sm" variant="primary" onClick={startExport} loading={busy === "导出前检查" || busy === "导出"} disabled={lock || shots.length === 0 || !!job}>
            <Icon name="upload" size={15} />
            导出 MP4
          </Button>
        </div>
      </header>

      {splitOpen && selectedShot ? (
        <SplitShotDialog key={selectedShot.id} shot={selectedShot} busy={busy === "拆分镜头"} close={() => setSplitOpen(false)} onSplit={splitShot} />
      ) : null}

      {planOpen && project ? (
        <PlanDialog project={project} busy={busy} readOnly={jobActive} close={() => setPlanOpen(false)} onProject={mergeProject} onSaveError={setError} />
      ) : null}

      {checkState ? (
        <ExportChecksDialog
          issues={checkState.issues}
          errors={checkState.errors}
          busy={busy === "导出"}
          close={() => setCheckState(null)}
          onExport={() => {
            exportVideo();
            setCheckState(null);
          }}
        />
      ) : null}

      {reviewIssues ? (
        <ReviewDialog
          issues={reviewIssues}
          shotTitles={shots.map((shot) => shot.title)}
          busy={busy === "生成分镜场景"}
          close={() => setReviewIssues(null)}
          onConfirm={confirmReviewAndGenerate}
        />
      ) : null}

      {componentOpen ? (
        <ComponentDialog
          close={() => setComponentOpen(false)}
          onSaved={(message) => {
            setNotice(message);
            setComponentOpen(false);
          }}
          onSaveError={(message) => setError(String(message))}
        />
      ) : null}

      {musicOpen && project ? (
        <MusicDialog
          project={project}
          assets={assets}
          busy={lock}
          initialKey={musicPreselect}
          close={() => {
            setMusicOpen(false);
            setMusicPreselect(null);
          }}
          onSaved={mergeProject}
          onSaveError={(message) => setError(String(message))}
        />
      ) : null}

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
            disabled={lock}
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
            {(() => {
              // 底层异常（英文堆栈、协议名）换成一句话说明，原文放 title 悬停可查。
              const shown = friendlyMessage(error);
              return (
                <pre className="whitespace-pre-wrap font-sans" title={shown.detail || undefined}>
                  {shown.message}
                  {shown.detail ? (
                    <span className="mt-1 block text-xs text-muted/70">悬停查看原始错误信息</span>
                  ) : null}
                </pre>
              );
            })()}
          </Alert>
        </div>
      ) : null}
      {notice ? (
        <div className="px-4 pt-3 sm:px-7 xl:px-9">
          <div className={cn("rounded-lg border px-3 py-2 text-sm", notice.tone === "error" ? "border-danger/40 bg-danger/10 text-danger" : notice.tone === "warning" ? "border-warning/40 bg-warning-panel text-warning" : "border-success/40 bg-success-panel text-success")}>
            <span>{notice.text}</span>
            <button type="button" className="ml-3 text-xs underline" onClick={() => setNoticeState(null)}>
              知道了
            </button>
          </div>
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
              {/* 成片质量检测（PRD 第三阶段）：有问题列出，合格显示规格一行。 */}
              {job.qc ? (
                job.qc.problems.length > 0 ? (
                  <span className="text-warning">
                    质量提示：{job.qc.problems.map((p) => p.message).join("；")}
                  </span>
                ) : (
                  <span className="text-muted">
                    质量合格：{job.qc.stats.width}×{job.qc.stats.height} ·{" "}
                    {job.qc.stats.duration.toFixed(1)}s
                    {job.qc.stats.audio ? " · 有声轨" : " · 无声轨"}
                  </span>
                )
              ) : null}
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
              <span className="text-muted">{renderStepLabel(job.current_step)}</span>
            </>
          )}
        </div>
      ) : null}

      {/* AI 任务行（设计 §8 / Part B §6.1）：在导出任务行下面，两行可同时存在。终态交给分支提示，行本身只在进行中显示。 */}
      {aiJobState && jobActive ? (
        <AiJobRow state={aiJobState} targetTitle={refineTargetTitle} cancelling={cancellingJob} connectionLost={aiJobConnectionLost} onCancel={cancelActiveJob} />
      ) : null}

      <div className="grid min-h-0 flex-1 grid-cols-1 gap-3 p-4 xl:grid-cols-[280px_minmax(0,1fr)_360px]">
        <aside className="flex min-h-0 flex-col gap-3">
          <div className="flex min-h-0 flex-1 flex-col gap-2">
            <div className="flex shrink-0 rounded-lg border border-line bg-panel p-1" role="tablist" aria-label="左栏内容">
              {(
                [
                  ["shots", "分镜"],
                  ["assets", "素材"],
                  ["plan", "策划"],
                  ["publish", "发布"],
                ] as const
              ).map(([value, label]) => (
                <button
                  key={value}
                  type="button"
                  role="tab"
                  aria-selected={sidebarTab === value}
                  onClick={() => setSidebarTab(value)}
                  className={cn(
                    "min-h-9 flex-1 rounded-md text-sm font-medium transition-colors",
                    sidebarTab === value ? "bg-selected text-accent-ink" : "text-muted hover:bg-hover hover:text-ink",
                  )}
                >
                  {label}
                  {value === "assets" && assets && assets.length > 0 ? <span className="ml-1 font-mono text-xs text-muted">{assets.length}</span> : null}
                </button>
              ))}
            </div>
            <div className="min-h-0 flex-1">
              {sidebarTab === "shots" ? (
                <ShotList
                  shots={shots}
                  selectedId={selectedShot?.id ?? null}
                  voicingShotId={voicingShotId}
                  onSelect={(id) => {
                    setSelectedShotId(id);
                    setSelectedElementId(null);
                    setSceneIssues([]);
                  }}
                  onMove={moveShot}
                  onDelete={deleteShot}
                  onAdd={addShot}
                  disabled={lock}
                />
              ) : sidebarTab === "assets" ? (
                <div className="flex min-h-0 flex-col gap-2">
                <div className="flex gap-1.5">
                  <Button size="sm" onClick={() => setComponentOpen(true)}>
                    AI 生成组件
                  </Button>
                  <Button
                    size="sm"
                    onClick={() => {
                      const key = window.prompt("要分享的组件 key（如 feature_map）：");
                      if (key) window.open(api.componentShareUrl(key.trim()), "_blank");
                    }}
                    title="导出组件分享包（JSON）：TSX 实现、两侧 props 与目录说明一并带走"
                  >
                    导出组件
                  </Button>
                  <Button size="sm" onClick={() => componentImportRef.current?.click()} title="导入组件分享包（应用到工作区，评审后提交）">
                    导入组件
                  </Button>
                  <input
                    ref={componentImportRef}
                    type="file"
                    accept=".json,application/json"
                    className="hidden"
                    aria-label="选择组件分享包文件"
                    onChange={(event) => {
                      void importComponentPackage(event.target.files?.[0]);
                      event.target.value = "";
                    }}
                  />
                </div>
                <AssetsPanel
                  assets={assets ?? []}
                  loading={assets === null}
                  uploads={uploads}
                  coverUrl={project.cover_url}
                  uploadError={uploadError}
                  onUpload={(files) => void uploadAssets(files)}
                  onInsert={insertAsset}
                  onSetCover={(asset) => void setAssetCover(asset)}
                  onSetMusic={(asset) => {
                    setMusicPreselect(asset.src);
                    setMusicOpen(true);
                  }}
                  onDelete={(asset) => void deleteAsset(asset)}
                  uploadDisabled={!!busy}
                  editDisabled={lock}
                />
                </div>
              ) : sidebarTab === "publish" ? (
                <PublishPanel project={project} onProject={mergeProject} onError={(message) => setError(String(message))} coverLocked={jobActive} />
              ) : (
                <PlanSummary
                  project={project}
                  onEdit={() => setPlanOpen(true)}
                  onSaveTemplate={async (name) => {
                    const saved = await api.saveProjectTemplate(projectId, name);
                    setNotice(`已存为自定义模板「${saved.label}」，新建项目时可以选用`);
                  }}
                />
              )}
            </div>
          </div>
        </aside>

        <section className="min-h-0">
          <ScenePlayer
            shot={selectedShot}
            canvas={projectCanvas}
            subtitleStyle={project?.subtitle_style ?? undefined}
            music={project?.music}
            projectDuration={project?.duration}
            onOpenMusic={jobActive ? undefined : () => setMusicOpen(true)}
            musicLocked={jobActive}
            selectedElementId={selectedElementId}
            onSelectElement={(id) => setSelectedElementId((prev) => (prev === id ? null : id))}
            onDragStartElement={setSelectedElementId}
            onDragElement={dragElement}
            onResizeElement={resizeElement}
            editable={!jobActive}
          />
        </section>

        <aside className="min-h-0">
          <Inspector
            shot={selectedShot}
            assets={assets ?? []}
            subtitleStyle={project?.subtitle_style ?? null}
            onRenderShot={renderCurrentShot}
            shotClip={shotClip}
            onChangeSubtitleStyle={patchSubtitleStyle}
            selectedElementId={selectedElementId}
            sceneIssues={sceneIssues}
            sceneIssuesBlocking={sceneIssuesBlocking}
            onSelectElement={setSelectedElementId}
            onPatchShot={patchShot}
            onApplyLayout={applyLayout}
            onChangeElementProps={changeElementProps}
            onDeleteElement={deleteElement}
            onChangeElementOrder={reorderElement}
            onChangeAnimations={changeAnimations}
            onChangeSubtitles={changeSubtitles}
            onAiEdit={async (instruction) => run("AI 修改", () => aiEdit(instruction))}
            refineJob={refineJob}
            refineTargetTitle={refineTargetTitle}
            refineUndoable={refineJob ? undoableRefineJobs.has(refineJob.id) : false}
            refineCancelling={storyboardCancelling}
            onStartRefine={startRefine}
            onCancelRefine={cancelActiveJob}
            onTTS={async (options) => run("配音", () => ttsShot(options))}
            onRenderMedia={async () => {
              run("渲染片段", () => renderMedia());
            }}
            historyEntries={history.entries}
            onJumpHistory={history.jumpTo}
            onRestoreVersion={async (version) => {
              // run 负责全局 busy 与错误提示；失败时由调用方展示具体原因。
              let failure: unknown = null;
              await run("恢复版本", async () => {
                try {
                  await restoreVersion(version);
                } catch (err: unknown) {
                  failure = err;
                }
              });
              if (failure) throw failure;
            }}
            busy={lock}
            readOnly={jobActive}
            readOnlyNotice={inspectorReadOnlyNotice}
            shotActions={shotActions}
          />
        </aside>
      </div>
      </div>
    </Shell>
  );
}
