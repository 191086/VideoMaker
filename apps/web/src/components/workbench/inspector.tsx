"use client";

import { useEffect, useState } from "react";
import {
  COLOR_TOKEN_NAMES,
  DESIGN_TOKENS,
  TYPE_TOKEN_NAMES,
  isColorToken,
  type ElementOf,
  type LayoutArchetype,
  type LayoutDensity,
  type Scene,
  type SceneIssue,
  type SceneLayout,
} from "@videomaker/scene-dsl";
import { isMediaRef, type SubtitleCue } from "@videomaker/animation";
import { Alert, Button, Field, Input, NumberField, Select, Spinner, Textarea, TextField } from "@/components/ui";
import type { TTSOptions } from "@/lib/api";
import { aiJobRowStepLabel, isJobActive, refineOutcome, refineOutcomeBanner, type AiJob, type RefineIssueData, type RefineResultData } from "@/lib/ai-job";
import type { SubtitleStyleData } from "@/lib/types";
import { Icon } from "@/components/icon";
import { api } from "@/lib/api";
import { assetAspectRatio } from "@/lib/assets";
import type { HistoryEntry } from "@/lib/history";
import { cn, relativeTime } from "@/lib/utils";
import type { Asset, SceneVersionSummary, Shot } from "@/lib/types";
import { AssetPicker } from "./assets-panel";
import { canReorder, LAYER_LABELS, type LayerAction } from "@/lib/elements";
import { ImageAnnotationFields, LineChartFields, TensorFields } from "./data-editors";
import { MotionEditor } from "./motion-editor";

type Tab = "shot" | "element" | "layout" | "ai" | "subtitles" | "history";

type LineChartProps = ElementOf<"line_chart">["props"];
type MatrixProps = ElementOf<"matrix">["props"];
type ImageProps = ElementOf<"image">["props"];

export const TTS_VOICES = [
  { value: "xiaoxiao", label: "晓晓（女声，温和）" },
  { value: "xiaoyi", label: "晓伊（女声，活泼）" },
  { value: "yunxi", label: "云希（男声，年轻）" },
  { value: "yunyang", label: "云扬（男声，播报）" },
];

/** 声音风格（PRD §5.7.1）：每种风格是一组音色 / 语速的缺省值，与后端 VOICE_STYLES 一一对应。 */
export const TTS_STYLES = [
  { value: "professional", label: "专业技术讲解", hint: "播报音色，语速稍慢" },
  { value: "natural", label: "自然口语", hint: "温和女声，正常语速" },
  { value: "teaching", label: "教学讲解", hint: "活泼女声，语速稍慢" },
  { value: "energetic", label: "短视频节奏", hint: "活泼女声，语速稍快" },
];

/** 语速的快捷档位（相对正常的百分比偏移）。 */
/** 把分镜里存的完整 voice id 映射回音色 key（id 里的音色名首字母大写，按小写匹配）；自定义 id 对不上时返回 null。 */
function voiceKeyOf(shot: Shot | null): string | null {
  const id = shot?.voice?.toLowerCase();
  if (!id) return null;
  const match = TTS_VOICES.find((v) => id.includes(v.value));
  return match?.value ?? null;
}

export const TTS_RATES = [
  { value: "auto", label: "跟随风格" },
  { value: "-20", label: "慢速 −20%" },
  { value: "-10", label: "稍慢 −10%" },
  { value: "0", label: "标准" },
  { value: "10", label: "稍快 +10%" },
  { value: "20", label: "快速 +20%" },
];

interface InspectorProps {
  shot: Shot | null;
  selectedElementId: string | null;
  sceneIssues: SceneIssue[];
  /** true：结构校验失败、修改没有应用；false：只是布局提示，修改已保存。 */
  sceneIssuesBlocking: boolean;
  onSelectElement: (id: string | null) => void;
  onPatchShot: (
    patch: Partial<
      Pick<Shot, "title" | "narration" | "visual" | "key_message" | "transition" | "duration" | "scene" | "layout" | "locked_elements">
    >,
  ) => void;
  onApplyLayout: (layout: SceneLayout) => void;
  onChangeElementProps: (elementId: string, props: Record<string, unknown>) => void;
  onDeleteElement: (elementId: string) => void;
  /** 调整叠放顺序：后画的元素盖在先画的上面。 */
  onChangeElementOrder: (elementId: string, action: LayerAction) => void;
  onChangeAnimations: (animations: unknown[]) => void;
  onChangeSubtitles: (cues: SubtitleCue[]) => void;
  /** 项目级字幕样式与它的修改（PRD §5.7.2）：改的是整个项目，预览与成片即时生效。 */
  subtitleStyle?: SubtitleStyleData | null;
  onChangeSubtitleStyle?: (patch: SubtitleStyleData) => void;
  /** 单独渲染当前分镜成 MP4（PRD §5.8.2 场景预览）；完成后给可播放 / 下载的片段地址。 */
  onRenderShot?: () => void;
  shotClip?: { url: string; cached: boolean } | null;
  onAiEdit: (instruction: string) => Promise<void>;
  /** 本项目最近一条 ai_refine 任务（进行中或带终态结果，Part B §6.2）：AI 页签的状态与结果都从它读。 */
  refineJob?: AiJob | null;
  /** refineJob 目标镜头的标题（步骤文案里用；浏览其他分镜时也不张冠李戴）。 */
  refineTargetTitle?: string | null;
  /** 该任务的结果经可撤销操作并入过（recovery / 兜底刷新显示不可撤销口径）。 */
  refineUndoable?: boolean;
  /** 取消请求已发出（页签按钮同步停在「正在取消…」，防重复 confirm 与重复请求）。 */
  refineCancelling?: boolean;
  /** 发起当前分镜的 AI 优化任务（工作台先 flush 自动保存再 POST，失败走错误横幅）。 */
  onStartRefine?: () => void;
  /** 取消进行中的 AI 优化任务（工作台负责确认与请求）。 */
  onCancelRefine?: () => void;
  onTTS: (options?: TTSOptions) => Promise<void>;
  /** 渲染场景里带 manim 的视频片段并回填 src（参数没变的片段直接命中缓存）。 */
  onRenderMedia?: () => Promise<void>;
  /** 项目素材库：image / video 元素从这里选来源。 */
  assets: Asset[];
  /** 本次会话的操作历史与「跳到某一步之后」；服务端版本快照的恢复。 */
  historyEntries: HistoryEntry[];
  onJumpHistory: (index: number) => void;
  onRestoreVersion: (version: number) => Promise<void>;
  busy: boolean;
  /** AI 任务进行中（设计 §7）：检查器文案与画布只读，动作按钮随 busy（=工作台 lock）停用。 */
  readOnly?: boolean;
  /** 只读时页签顶部的提示（工作台按任务 kind 写好取消按钮的名字）。 */
  readOnlyNotice?: string | null;
  /** 「分镜」页签顶部的镜头操作（PRD §5.2.4），由工作台执行。 */
  shotActions: ShotActions;
}

/** 复制、拆分、合并、只重新生成这一镜：结构性的操作都从「分镜」页签发起。 */
export interface ShotActions {
  onDuplicate: () => void;
  onSplit: () => void;
  onMergeNext: () => void;
  onRegenerate: () => void;
  /** 后面还有镜头，才能与下一镜合并。 */
  hasNext: boolean;
  /** 旁白里至少要有一处停顿才能拆分。 */
  canSplit: boolean;
}

export function Inspector(props: InspectorProps) {
  const [tab, setTab] = useState<Tab>("shot");
  const { shot, selectedElementId } = props;

  // 画布上点选元素时切换到「元素」页（渲染期间根据 props 调整 state）。
  const [prevSelected, setPrevSelected] = useState(selectedElementId);
  if (prevSelected !== selectedElementId) {
    setPrevSelected(selectedElementId);
    if (selectedElementId) setTab("element");
  }

  if (!shot) {
    return <div className="p-4 text-sm text-muted">选择一个分镜后在这里编辑。</div>;
  }

  const element = shot.scene?.elements.find((e) => e.id === selectedElementId) ?? null;

  return (
    <div className="flex h-full flex-col">
      <div className="mb-3 flex gap-1 rounded-lg bg-background p-1 text-xs">
        {(
          [
            ["shot", "分镜"],
            ["element", "元素"],
            ["layout", "布局"],
            ["ai", "AI 修改"],
            ["subtitles", "字幕"],
            ["history", "历史"],
          ] as [Tab, string][]
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            onClick={() => setTab(key)}
            className={cn("flex-1 rounded-md px-2 py-1.5", tab === key ? "bg-hover text-ink" : "text-muted hover:text-ink")}
          >
            {label}
          </button>
        ))}
      </div>

      {/* 任务只读（设计 §7）按页签套 fieldset disabled：AI 页签的优化面板在 fieldset 之外——
          取消优化是任务进行中的三个取消入口之一（Part B §5.4），不能被只读停用。 */}
      <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex-1 space-y-4 overflow-y-auto pr-1">
        {props.readOnlyNotice ? <Alert tone="info">{props.readOnlyNotice}</Alert> : null}
        {props.sceneIssues.length > 0 && (tab === "element") ? (
          <Alert tone={props.sceneIssuesBlocking ? "error" : "warning"}>
            <div className="font-medium">
              {props.sceneIssuesBlocking ? "场景校验未通过，这次修改没有应用：" : "布局提示（修改已保存，可以继续调整）："}
            </div>
            <ul className="mt-1 list-disc pl-4">
              {props.sceneIssues.slice(0, 6).map((issue, i) => (
                <li key={i}>
                  <span className="font-mono">{issue.path}</span>：{issue.message}
                </li>
              ))}
            </ul>
          </Alert>
        ) : null}

        {shot.dsl_errors ? (
          <Alert tone="error">
            <div className="font-medium">
              {shot.dsl_status === "error" ? "AI 生成的场景未通过校验，已保留上一版本：" : "部分内容需要处理："}
            </div>
            <ul className="mt-1 list-disc pl-4">
              {shot.dsl_errors.slice(0, 4).map((issue, i) => (
                <li key={i}>
                  <span className="font-mono">{issue.path}</span>：{issue.message}
                </li>
              ))}
            </ul>
            {/* 片段渲染失败时分镜状态仍是 ok：保留在画面里的占位面板可以在这里重试。 */}
            {shot.dsl_status !== "error" && props.onRenderMedia ? (
              <Button size="sm" className="mt-2" loading={props.busy} disabled={props.busy} onClick={() => void props.onRenderMedia?.()}>
                重新渲染片段
              </Button>
            ) : null}
          </Alert>
        ) : null}

        {tab === "shot" ? (
          <fieldset disabled={props.readOnly || undefined} className="m-0 space-y-4 border-0 p-0">
            <ShotTab key={shot.id} {...props} shot={shot} />
          </fieldset>
        ) : null}
        {tab === "element" ? (
          <fieldset disabled={props.readOnly || undefined} className="m-0 space-y-4 border-0 p-0">
            <Field label="选择元素">
              <Select value={selectedElementId ?? ""} onChange={(e) => props.onSelectElement(e.target.value || null)}>
                <option value="">— 在画布上点击或选择 —</option>
                {shot.scene?.elements.map((e) => (
                  <option key={e.id} value={e.id}>
                    {e.id}（{e.type}）
                  </option>
                ))}
              </Select>
            </Field>
            {element ? (
              <ElementEditor
                key={element.id}
                element={element}
                scene={shot.scene as Scene}
                locked={(shot.locked_elements ?? []).includes(element.id)}
                onChangeProps={(next) => props.onChangeElementProps(element.id, next)}
                onDelete={() => props.onDeleteElement(element.id)}
                layerIndex={shot.scene?.elements.findIndex((e) => e.id === element.id) ?? -1}
                layerCount={shot.scene?.elements.length ?? 0}
                onChangeOrder={(action) => props.onChangeElementOrder(element.id, action)}
                onChangeAnimations={props.onChangeAnimations}
                onRenderMedia={props.onRenderMedia}
                assets={props.assets}
                busy={props.busy}
                onToggleLock={() => {
                  const locked = new Set(shot.locked_elements ?? []);
                  if (locked.has(element.id)) locked.delete(element.id);
                  else locked.add(element.id);
                  props.onPatchShot({ locked_elements: [...locked] });
                }}
              />
            ) : shot.scene ? (
              <p className="text-xs text-muted/70">在下拉里选一个元素，或直接在画布上点击。</p>
            ) : (
              <p className="text-xs text-muted/70">该分镜还没有场景：先用「生成分镜」或「重新生成场景」生成，再在这里编辑元素。</p>
            )}
          </fieldset>
        ) : null}
        {tab === "layout" ? (
          <fieldset disabled={props.readOnly || undefined} className="m-0 space-y-4 border-0 p-0">
            <LayoutTab key={shot.id} shot={shot} onApplyLayout={props.onApplyLayout} />
          </fieldset>
        ) : null}
        {tab === "ai" ? (
          <AiTab
            key={shot.id}
            shot={shot}
            onAiEdit={props.onAiEdit}
            refineJob={props.refineJob ?? null}
            refineTargetTitle={props.refineTargetTitle ?? null}
            refineUndoable={props.refineUndoable ?? false}
            refineCancelling={props.refineCancelling ?? false}
            onStartRefine={props.onStartRefine ?? (() => {})}
            onCancelRefine={props.onCancelRefine ?? (() => {})}
            busy={props.busy}
            readOnly={props.readOnly ?? false}
          />
        ) : null}
        {tab === "subtitles" ? (
          <fieldset disabled={props.readOnly || undefined} className="m-0 space-y-4 border-0 p-0">
            <SubtitlesTab
              shot={shot}
              onChangeSubtitles={props.onChangeSubtitles}
              style={props.subtitleStyle ?? null}
              onChangeStyle={props.onChangeSubtitleStyle}
            />
          </fieldset>
        ) : null}
        {tab === "history" ? (
          <HistoryTab
            key={shot.id}
            shot={shot}
            entries={props.historyEntries}
            onJump={props.onJumpHistory}
            onRestore={props.onRestoreVersion}
            busy={props.busy}
          />
        ) : null}
      </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// 分镜
// ---------------------------------------------------------------------------

function ShotTab({
  shot,
  onPatchShot,
  onTTS,
  busy,
  shotActions,
  onRenderShot,
  shotClip,
}: Pick<InspectorProps, "shot" | "onPatchShot" | "onTTS" | "busy" | "shotActions" | "onRenderShot" | "shotClip">) {
  // 配音参数的本地草稿：风格提供缺省值，音色与语速可以单独覆盖；切分镜时跟随该分镜上次配音的取值。
  const [style, setStyle] = useState(shot?.voice_style ?? "natural");
  const [voice, setVoice] = useState(voiceKeyOf(shot) ?? "auto");
  const [rate, setRate] = useState(shot?.voice_rate ?? "auto");

  const speech = (): TTSOptions => ({
    style,
    ...(voice === "auto" ? {} : { voice }),
    ...(rate === "auto" ? {} : { rate: Number(rate) }),
  });
  return (
    <>
      <ShotActionRow actions={shotActions} busy={busy} />
      <Field label="标题">
        <Input value={shot!.title} onChange={(e) => onPatchShot({ title: e.target.value })} />
      </Field>
      <Field label="旁白" hint="修改后需要重新配音">
        <Textarea rows={5} value={shot!.narration} onChange={(e) => onPatchShot({ narration: e.target.value })} />
      </Field>
      <Field label="画面描述" hint="给 AI 的提示">
        <Textarea rows={3} value={shot!.visual} onChange={(e) => onPatchShot({ visual: e.target.value })} />
      </Field>
      <Field label="核心知识点" hint="这个镜头要让观众记住的一句话">
        <Textarea
          rows={2}
          value={shot!.key_message ?? ""}
          onChange={(e) => onPatchShot({ key_message: e.target.value.trim() || null })}
        />
      </Field>
      {shot!.components && shot!.components.length > 0 ? (
        <div className="text-xs text-muted">
          建议动画类型
          <span className="ml-1.5 font-mono text-ink/80">{shot!.components.join("、")}</span>
        </div>
      ) : null}
      <Field label="入场转场" hint="写进场景的 transition">
        <Select value={shot!.transition ?? "none"} onChange={(e) => onPatchShot({ transition: e.target.value as Shot["transition"] })}>
          <option value="none">无</option>
          <option value="fade">淡入</option>
          <option value="slide">滑入</option>
          <option value="wipe">擦除</option>
        </Select>
      </Field>
      <Field label="时长（秒）">
        <Input
          type="number"
          min={1}
          max={120}
          step={0.5}
          value={shot!.duration}
          onChange={(e) => onPatchShot({ duration: Math.max(1, Number(e.target.value) || 1) })}
        />
      </Field>
      <div className="rounded-lg border border-line bg-background p-3">
        <div className="mb-2 text-xs font-medium text-muted">配音</div>
        <div className="grid gap-2">
          <Select value={style} onChange={(e) => setStyle(e.target.value)}>
            {TTS_STYLES.map((item) => (
              <option key={item.value} value={item.value}>
                {item.label} · {item.hint}
              </option>
            ))}
          </Select>
          <div className="flex items-center gap-2">
            <Select value={voice} onChange={(e) => setVoice(e.target.value)} wrapperClassName="flex-1" aria-label="音色">
              <option value="auto">音色：跟随风格</option>
              {TTS_VOICES.map((v) => (
                <option key={v.value} value={v.value}>
                  {v.label}
                </option>
              ))}
            </Select>
            <Select value={rate} onChange={(e) => setRate(e.target.value)} wrapperClassName="flex-1" aria-label="语速">
              {TTS_RATES.map((item) => (
                <option key={item.value} value={item.value}>
                  语速：{item.label}
                </option>
              ))}
            </Select>
          </div>
          <Button variant="primary" size="sm" loading={busy} onClick={() => void onTTS(speech())} disabled={!shot!.narration.trim() || busy}>
            {shot!.has_audio ? "重新配音" : "生成配音"}
          </Button>
        </div>
        <p className="mt-2 text-xs text-muted/70">
          {shot!.has_audio ? `已配音 ${shot!.audio_duration?.toFixed(1) ?? "?"}s · ${shot!.voice ?? ""}` : "尚未配音"}
        </p>
        {onRenderShot ? (
          <div className="mt-2 border-t border-line pt-2">
            <div className="flex items-center gap-2">
              <Button size="sm" onClick={onRenderShot} disabled={!shot!.has_audio || Boolean(busy)} title="单独渲染这一镜成 MP4（PRD §5.8.2 场景预览）">
                渲染这一镜
              </Button>
              {shotClip ? (
                <>
                  <a className="text-xs text-accent-ink underline" href={shotClip.url} target="_blank" rel="noreferrer">
                    打开片段
                  </a>
                  <a className="text-xs text-accent-ink underline" href={shotClip.url} download>
                    下载
                  </a>
                </>
              ) : null}
            </div>
            <p className="mt-1 text-xs text-muted/70">场景、字幕或配音没变时直接复用上次渲染的片段。</p>
          </div>
        ) : null}
      </div>
      <p className="text-xs text-muted/70">场景版本 v{shot!.scene_version} · 最近保存 {new Date(shot!.updated_at).toLocaleTimeString()}</p>
    </>
  );
}

const actionButton =
  "inline-flex min-h-8 items-center justify-center gap-1 rounded-md border border-line bg-background px-2 text-xs font-medium text-ink/80 transition-colors hover:bg-hover hover:text-ink disabled:cursor-not-allowed disabled:opacity-40";

function ShotActionRow({ actions, busy }: { actions: ShotActions; busy: boolean }) {
  return (
    <div className="grid grid-cols-2 gap-2" aria-label="镜头操作">
      <button type="button" className={actionButton} onClick={actions.onDuplicate} disabled={busy} title="复制一份，紧跟在这一镜后面">
        复制镜头
      </button>
      <button
        type="button"
        className={actionButton}
        onClick={actions.onSplit}
        disabled={busy || !actions.canSplit}
        title={actions.canSplit ? "按句把这一镜拆成几个" : "旁白里没有可以拆开的停顿：先用标点断句"}
      >
        拆分镜头
      </button>
      <button
        type="button"
        className={actionButton}
        onClick={actions.onMergeNext}
        disabled={busy || !actions.hasNext}
        title={actions.hasNext ? "与下一镜合并：保留这一镜的场景，两镜的旁白与画面描述并进来" : "后面没有镜头了"}
      >
        与下一镜合并
      </button>
      <button
        type="button"
        className={actionButton}
        onClick={actions.onRegenerate}
        disabled={busy}
        title="只换这一镜的场景，其他镜头不受影响；上一版留在「历史」里"
      >
        <Icon name="sparkle" size={13} />
        重新生成场景
      </button>
    </div>
  );
}

// ---------------------------------------------------------------------------
// 布局（语义化编辑）
// ---------------------------------------------------------------------------

type HeroSlots = Extract<SceneLayout, { archetype: "hero_statement" }>["slots"];
type CurveSlots = Extract<SceneLayout, { archetype: "curve_annotation" }>["slots"];
type BarSlots = Extract<SceneLayout, { archetype: "bar_comparison" }>["slots"];
type PipelineSlots = Extract<SceneLayout, { archetype: "pipeline" }>["slots"];
type TokenSlots = Extract<SceneLayout, { archetype: "token_attention" }>["slots"];

function defaultLayout(archetype: LayoutArchetype, shot: Shot): SceneLayout {
  if (archetype === "hero_statement") {
    return { archetype, density: "normal", slots: { headline: shot.title } };
  }
  if (archetype === "curve_annotation") {
    return {
      archetype,
      density: "normal",
      slots: {
        title: shot.title,
        chart: {
          points: [
            { x: 0, y: 1 },
            { x: 1, y: 0.5 },
            { x: 2, y: 1 },
          ],
          xMin: 0,
          xMax: 2,
          yMin: 0,
          yMax: 1,
          smooth: true,
          areaFill: true,
        },
        annotation: { at: { x: 1, y: 0.5 }, text: "关键点" },
      },
    };
  }
  if (archetype === "pipeline") {
    return {
      archetype,
      density: "normal",
      slots: {
        title: shot.title,
        steps: [
          { label: "步骤 1", detail: "说明" },
          { label: "步骤 2", detail: "说明" },
        ],
      },
    };
  }
  if (archetype === "bar_comparison") {
    return {
      archetype,
      density: "normal",
      slots: {
        title: shot.title,
        chart: {
          data: [3.2, 2.1, 1.4, 0.9],
          labels: ["A", "B", "C", "D"],
        },
        annotation: { index: 0, text: "最高" },
      },
    };
  }
  return {
    archetype,
    density: "normal",
    slots: {
      title: shot.title,
      tokens: [
        { text: "token 1", weight: 0.8 },
        { text: "token 2", weight: 0.5 },
      ],
      focus: 0,
    },
  };
}

function LayoutTab({ shot, onApplyLayout }: { shot: Shot; onApplyLayout: (layout: SceneLayout) => void }) {
  const [draft, setDraft] = useState<SceneLayout>(() =>
    shot.layout ? { ...shot.layout, density: shot.layout.density ?? "normal" } : defaultLayout("hero_statement", shot),
  );
  const updateSlots = (patch: Record<string, unknown>) =>
    setDraft({ ...draft, slots: { ...draft.slots, ...patch } } as SceneLayout);

  return (
    <>
      {!shot.layout ? (
        // 说明性提示而不是报错：绝对坐标场景本来就合法，只是换一种编辑方式。
        <Alert tone="info">
          当前分镜没有 layout（可能是绝对坐标场景）。选择原型并应用，即可转换为可语义编辑的布局。
        </Alert>
      ) : null}

      <Field label="布局原型">
        <Select
          value={draft.archetype}
          onChange={(event) => {
            const next = event.target.value as LayoutArchetype;
            if (next !== draft.archetype) setDraft(defaultLayout(next, shot));
          }}
        >
          <option value="hero_statement">hero_statement · 核心结论</option>
          <option value="curve_annotation">curve_annotation · 曲线注释</option>
          <option value="bar_comparison">bar_comparison · 柱状对比</option>
          <option value="pipeline">pipeline · 流程</option>
          <option value="token_attention">token_attention · 注意力</option>
        </Select>
      </Field>
      <Field label="信息密度">
        <Select
          value={draft.density}
          onChange={(event) => setDraft({ ...draft, density: event.target.value as LayoutDensity })}
        >
          <option value="compact">紧凑</option>
          <option value="normal">标准</option>
          <option value="comfortable">舒适</option>
        </Select>
      </Field>

      {draft.archetype === "hero_statement" ? (
        <HeroSlotsEditor slots={draft.slots} onChange={(slots) => updateSlots({ ...slots })} />
      ) : null}
      {draft.archetype === "curve_annotation" ? (
        <CurveSlotsEditor slots={draft.slots} onChange={(slots) => updateSlots({ ...slots })} />
      ) : null}
      {draft.archetype === "bar_comparison" ? (
        <BarSlotsEditor slots={draft.slots} onChange={(slots) => updateSlots({ ...slots })} />
      ) : null}
      {draft.archetype === "pipeline" ? (
        <PipelineSlotsEditor slots={draft.slots} onChange={(slots) => updateSlots({ ...slots })} />
      ) : null}
      {draft.archetype === "token_attention" ? (
        <TokenSlotsEditor slots={draft.slots} onChange={(slots) => updateSlots({ ...slots })} />
      ) : null}

      <Button variant="primary" onClick={() => onApplyLayout(draft)}>
        应用布局
      </Button>
      <p className="text-xs text-muted/70">应用后会重新计算几何并覆盖当前元素；已锁定的元素会原样保留。</p>
    </>
  );
}

function HeroSlotsEditor({ slots, onChange }: { slots: HeroSlots; onChange: (slots: HeroSlots) => void }) {
  return (
    <>
      <Field label="小标题 kicker">
        <Input value={slots.kicker ?? ""} onChange={(event) => onChange({ ...slots, kicker: event.target.value || undefined })} />
      </Field>
      <Field label="大字标题 headline">
        <Textarea rows={3} value={slots.headline} onChange={(event) => onChange({ ...slots, headline: event.target.value })} />
      </Field>
      <Field label="补充说明 sub">
        <Textarea rows={3} value={slots.sub ?? ""} onChange={(event) => onChange({ ...slots, sub: event.target.value || undefined })} />
      </Field>
    </>
  );
}

function CurveSlotsEditor({ slots, onChange }: { slots: CurveSlots; onChange: (slots: CurveSlots) => void }) {
  const [pointsText, setPointsText] = useState(() => JSON.stringify(slots.chart.points, null, 2));
  const [pointsError, setPointsError] = useState<string | null>(null);
  const applyPoints = () => {
    try {
      const points = JSON.parse(pointsText);
      if (!Array.isArray(points) || points.length < 2) throw new Error("至少需要 2 个点");
      onChange({ ...slots, chart: { ...slots.chart, points } });
      setPointsError(null);
    } catch (error) {
      setPointsError(error instanceof Error ? error.message : "JSON 解析失败");
    }
  };
  return (
    <>
      <Field label="标题">
        <Input value={slots.title} onChange={(event) => onChange({ ...slots, title: event.target.value })} />
      </Field>
      <Field label="注释文字">
        <Input
          value={slots.annotation.text}
          onChange={(event) => onChange({ ...slots, annotation: { ...slots.annotation, text: event.target.value } })}
        />
      </Field>
      <div className="grid grid-cols-2 gap-2">
        <Field label="注释 at.x">
          <Input
            type="number"
            value={slots.annotation.at.x}
            onChange={(event) =>
              onChange({ ...slots, annotation: { ...slots.annotation, at: { ...slots.annotation.at, x: Number(event.target.value) } } })
            }
          />
        </Field>
        <Field label="注释 at.y">
          <Input
            type="number"
            value={slots.annotation.at.y}
            onChange={(event) =>
              onChange({ ...slots, annotation: { ...slots.annotation, at: { ...slots.annotation.at, y: Number(event.target.value) } } })
            }
          />
        </Field>
      </div>
      <div className="grid grid-cols-2 gap-2">
        <Field label="xMin">
          <Input type="number" value={slots.chart.xMin} onChange={(event) => onChange({ ...slots, chart: { ...slots.chart, xMin: Number(event.target.value) } })} />
        </Field>
        <Field label="xMax">
          <Input type="number" value={slots.chart.xMax} onChange={(event) => onChange({ ...slots, chart: { ...slots.chart, xMax: Number(event.target.value) } })} />
        </Field>
        <Field label="yMin">
          <Input type="number" value={slots.chart.yMin} onChange={(event) => onChange({ ...slots, chart: { ...slots.chart, yMin: Number(event.target.value) } })} />
        </Field>
        <Field label="yMax">
          <Input type="number" value={slots.chart.yMax} onChange={(event) => onChange({ ...slots, chart: { ...slots.chart, yMax: Number(event.target.value) } })} />
        </Field>
      </div>
      <Field label="曲线点 points（JSON）">
        <Textarea rows={6} className="font-mono text-[11px]" value={pointsText} onChange={(event) => setPointsText(event.target.value)} />
        <div className="mt-1 flex items-center gap-2">
          <Button size="sm" onClick={applyPoints}>
            应用 points
          </Button>
          {pointsError ? <span className="text-xs text-danger">{pointsError}</span> : null}
        </div>
      </Field>
      <Field label="公式 formula">
        <Input value={slots.formula ?? ""} onChange={(event) => onChange({ ...slots, formula: event.target.value || undefined })} />
      </Field>
      <Field label="说明 caption">
        <Input value={slots.caption ?? ""} onChange={(event) => onChange({ ...slots, caption: event.target.value || undefined })} />
      </Field>
    </>
  );
}

function BarSlotsEditor({ slots, onChange }: { slots: BarSlots; onChange: (slots: BarSlots) => void }) {
  const [dataText, setDataText] = useState(() => JSON.stringify(slots.chart.data, null, 2));
  const [dataError, setDataError] = useState<string | null>(null);
  const applyData = () => {
    try {
      const data = JSON.parse(dataText);
      if (!Array.isArray(data) || data.length === 0 || data.some((value) => typeof value !== "number")) {
        throw new Error("data 必须是非空数字数组");
      }
      onChange({ ...slots, chart: { ...slots.chart, data } });
      setDataError(null);
    } catch (error) {
      setDataError(error instanceof Error ? error.message : "JSON 解析失败");
    }
  };
  return (
    <>
      <Field label="标题">
        <Input value={slots.title} onChange={(event) => onChange({ ...slots, title: event.target.value })} />
      </Field>
      <Field label="柱子数值 data（JSON 数组）">
        <Textarea rows={4} className="font-mono text-[11px]" value={dataText} onChange={(event) => setDataText(event.target.value)} />
        <div className="mt-1 flex items-center gap-2">
          <Button size="sm" onClick={applyData}>
            应用 data
          </Button>
          {dataError ? <span className="text-xs text-danger">{dataError}</span> : null}
        </div>
      </Field>
      <Field label="类别标签 labels（逗号分隔）">
        <Input
          value={(slots.chart.labels ?? []).join(", ")}
          onChange={(event) =>
            onChange({
              ...slots,
              chart: {
                ...slots.chart,
                labels: event.target.value.trim() ? event.target.value.split(/[,，]/).map((item) => item.trim()) : undefined,
              },
            })
          }
        />
      </Field>
      <Field label="注释柱下标 index">
        <Input
          type="number"
          min={0}
          max={Math.max(0, slots.chart.data.length - 1)}
          value={slots.annotation.index}
          onChange={(event) => onChange({ ...slots, annotation: { ...slots.annotation, index: Number(event.target.value) } })}
        />
      </Field>
      <Field label="注释文字">
        <Input value={slots.annotation.text} onChange={(event) => onChange({ ...slots, annotation: { ...slots.annotation, text: event.target.value } })} />
      </Field>
      <Field label="公式 formula">
        <Input value={slots.formula ?? ""} onChange={(event) => onChange({ ...slots, formula: event.target.value || undefined })} />
      </Field>
      <Field label="说明 caption">
        <Input value={slots.caption ?? ""} onChange={(event) => onChange({ ...slots, caption: event.target.value || undefined })} />
      </Field>
    </>
  );
}

function PipelineSlotsEditor({ slots, onChange }: { slots: PipelineSlots; onChange: (slots: PipelineSlots) => void }) {
  const updateStep = (index: number, patch: Partial<PipelineSlots["steps"][number]>) =>
    onChange({ ...slots, steps: slots.steps.map((step, i) => (i === index ? { ...step, ...patch } : step)) });
  return (
    <>
      <Field label="标题">
        <Input value={slots.title} onChange={(event) => onChange({ ...slots, title: event.target.value })} />
      </Field>
      <div className="space-y-2">
        {slots.steps.map((step, index) => (
          <div key={index} className="rounded-lg border border-line bg-background p-2">
            <div className="mb-1 text-xs text-muted">步骤 {index + 1}</div>
            <Input value={step.label} onChange={(event) => updateStep(index, { label: event.target.value })} />
            <Input className="mt-2" value={step.detail ?? ""} onChange={(event) => updateStep(index, { detail: event.target.value || undefined })} />
            <div className="mt-2 flex justify-end">
              <Button
                size="sm"
                variant="ghost"
                disabled={slots.steps.length <= 2}
                onClick={() => onChange({ ...slots, steps: slots.steps.filter((_, i) => i !== index) })}
              >
                删除步骤
              </Button>
            </div>
          </div>
        ))}
      </div>
      <Button size="sm" disabled={slots.steps.length >= 6} onClick={() => onChange({ ...slots, steps: [...slots.steps, { label: "新步骤" }] })}>
        + 添加步骤
      </Button>
      <Field label="补充说明 note">
        <Input value={slots.note ?? ""} onChange={(event) => onChange({ ...slots, note: event.target.value || undefined })} />
      </Field>
    </>
  );
}

function TokenSlotsEditor({ slots, onChange }: { slots: TokenSlots; onChange: (slots: TokenSlots) => void }) {
  const updateToken = (index: number, patch: Partial<TokenSlots["tokens"][number]>) =>
    onChange({ ...slots, tokens: slots.tokens.map((token, i) => (i === index ? { ...token, ...patch } : token)) });
  return (
    <>
      <Field label="标题">
        <Input value={slots.title} onChange={(event) => onChange({ ...slots, title: event.target.value })} />
      </Field>
      <div className="space-y-2">
        {slots.tokens.map((token, index) => (
          <div key={index} className="rounded-lg border border-line bg-background p-2">
            <div className="mb-1 text-xs text-muted">token {index + 1}</div>
            <Input value={token.text} onChange={(event) => updateToken(index, { text: event.target.value })} />
            <Input
              className="mt-2"
              type="number"
              min={0}
              max={1}
              step={0.05}
              value={token.weight ?? ""}
              onChange={(event) => updateToken(index, { weight: event.target.value === "" ? undefined : Number(event.target.value) })}
            />
            <div className="mt-2 flex justify-end">
              <Button
                size="sm"
                variant="ghost"
                disabled={slots.tokens.length <= 2}
                onClick={() => onChange({ ...slots, tokens: slots.tokens.filter((_, i) => i !== index) })}
              >
                删除 token
              </Button>
            </div>
          </div>
        ))}
      </div>
      <Button size="sm" disabled={slots.tokens.length >= 8} onClick={() => onChange({ ...slots, tokens: [...slots.tokens, { text: "新 token" }] })}>
        + 添加 token
      </Button>
      <div className="grid grid-cols-2 gap-2">
        <Field label="focus 下标">
          <Input
            type="number"
            min={0}
            max={Math.max(0, slots.tokens.length - 1)}
            value={slots.focus ?? 0}
            onChange={(event) => onChange({ ...slots, focus: Number(event.target.value) })}
          />
        </Field>
        <Field label="补充说明 note">
          <Input value={slots.note ?? ""} onChange={(event) => onChange({ ...slots, note: event.target.value || undefined })} />
        </Field>
      </div>
    </>
  );
}

// ---------------------------------------------------------------------------
// 元素
// ---------------------------------------------------------------------------

/** 下拉里的「自定义」哨兵：表示当前值不是令牌（或要改成非令牌值）。 */
const CUSTOM = "__custom__";
const EMPTY = "";
const HEX6 = /^#[0-9a-fA-F]{6}$/;

const COLOR_OPTIONS = COLOR_TOKEN_NAMES.map((name) => ({
  value: name,
  // 令牌名放前面：下拉窄、选项长被截断时，先露出来的是能直接写进 DSL 的名字。
  label: `${name} · ${DESIGN_TOKENS.color[name].label}`,
}));
/** 非令牌但 DSL 接受的关键字：布局原型会用 stroke / fill: "none" 表示不绘制。 */
const COLOR_KEYWORD_OPTIONS = [
  { value: "none", label: "不绘制 · none" },
  { value: "transparent", label: "透明 · transparent" },
];
const COLOR_KEYWORDS = new Set(COLOR_KEYWORD_OPTIONS.map((option) => option.value));
const TYPE_OPTIONS = TYPE_TOKEN_NAMES.map((name) => ({
  value: name,
  label: `${DESIGN_TOKENS.type[name].label} · ${name}（${DESIGN_TOKENS.type[name].value}px）`,
}));

/** 颜色字段：优先选设计令牌（随项目配色变化、全片一致），令牌表达不了时用取色器自定义。 */
function ColorField({ label, value, onChange }: { label: string; value: unknown; onChange: (v: string | undefined) => void }) {
  const current = typeof value === "string" ? value : undefined;
  const token = current !== undefined && isColorToken(current) ? current : undefined;
  const keyword = current !== undefined && COLOR_KEYWORDS.has(current) ? current : undefined;
  const custom = current !== undefined && HEX6.test(current) ? current : "#000000";
  const selectValue = token ?? keyword ?? (current === undefined ? EMPTY : CUSTOM);
  return (
    <Field label={label}>
      <div className="flex gap-1">
        <Select
          wrapperClassName="min-w-0 flex-1"
          value={selectValue}
          onChange={(e) => {
            const next = e.target.value;
            onChange(next === EMPTY ? undefined : next === CUSTOM ? custom : next);
          }}
        >
          <option value={EMPTY}>默认</option>
          {COLOR_OPTIONS.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
          {COLOR_KEYWORD_OPTIONS.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
          <option value={CUSTOM}>自定义…</option>
        </Select>
        {current !== undefined && token === undefined && keyword === undefined ? (
          <Input
            type="color"
            aria-label={`${label} 自定义色值`}
            className="w-9 shrink-0 px-1"
            value={custom}
            onChange={(e) => onChange(e.target.value)}
          />
        ) : null}
      </div>
    </Field>
  );
}

/** 字号字段：字阶令牌随项目的字号缩放一起变化；也可以填具体像素值。 */
function FontSizeField({ label, value, onChange }: { label: string; value: unknown; onChange: (v: number | string | undefined) => void }) {
  const token = typeof value === "string" ? value : undefined;
  const selectValue = token ?? (value === undefined ? EMPTY : CUSTOM);
  return (
    <Field label={label}>
      <div className="flex gap-1">
        <Select
          wrapperClassName="min-w-0 flex-1"
          value={selectValue}
          onChange={(e) => {
            const next = e.target.value;
            if (next === EMPTY) onChange(undefined);
            // 切到自定义时给一个正文字号作为起点，用户再微调。
            else if (next === CUSTOM) onChange(32);
            else onChange(next);
          }}
        >
          <option value={EMPTY}>默认</option>
          {TYPE_OPTIONS.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
          <option value={CUSTOM}>自定义…</option>
        </Select>
        {typeof value === "number" ? (
          <Input
            type="number"
            aria-label={`${label} 自定义像素值`}
            className="w-20 shrink-0"
            value={value}
            onChange={(e) => onChange(e.target.value === "" ? undefined : Number(e.target.value))}
          />
        ) : null}
      </div>
    </Field>
  );
}

interface ElementEditorProps {
  element: Scene["elements"][number];
  scene: Scene;
  locked: boolean;
  onChangeProps: (next: Record<string, unknown>) => void;
  onDelete: () => void;
  onChangeAnimations: (animations: unknown[]) => void;
  onRenderMedia?: () => Promise<void>;
  assets: Asset[];
  busy: boolean;
  onToggleLock: () => void;
  /** 元素在叠放顺序里的位置（0 是最底层）与总数。 */
  layerIndex: number;
  layerCount: number;
  onChangeOrder: (action: LayerAction) => void;
}

function ElementEditor({
  element,
  scene,
  locked,
  onChangeProps,
  onDelete,
  layerIndex,
  layerCount,
  onChangeOrder,
  onChangeAnimations,
  onRenderMedia,
  assets,
  busy,
  onToggleLock,
}: ElementEditorProps) {
  const props = element.props as Record<string, unknown>;
  const setProp = (key: string, value: unknown) => onChangeProps({ ...props, [key]: value });
  const isArrow = element.type === "arrow";
  const isText = element.type === "text" || element.type === "formula";
  const animations = scene.animations.filter((a) => a.target === element.id);

  const [animText, setAnimText] = useState(() => JSON.stringify(animations, null, 2));
  // scene.animations 的引用只在场景真正变化时才变，用它判断是否需要刷新文本框。
  const [prevSceneAnimations, setPrevSceneAnimations] = useState(scene.animations);
  if (prevSceneAnimations !== scene.animations) {
    setPrevSceneAnimations(scene.animations);
    setAnimText(JSON.stringify(animations, null, 2));
  }

  const applyAnimations = () => {
    try {
      const parsed: unknown = JSON.parse(animText);
      if (Array.isArray(parsed)) onChangeAnimations(parsed);
    } catch {
      // 保持原值，解析失败时不提交
    }
  };

  // Manim 片段的参数：只填参数、不写代码；保存分镜时按新参数渲染（命中的缓存不会重渲染）。
  const manim = element.type === "video" ? (props.manim as { template?: string; params?: Record<string, unknown> } | undefined) : undefined;
  const [manimText, setManimText] = useState(() => JSON.stringify(manim?.params ?? {}, null, 2));
  const [prevManimParams, setPrevManimParams] = useState(manim?.params);
  if (prevManimParams !== manim?.params) {
    setPrevManimParams(manim?.params);
    setManimText(JSON.stringify(manim?.params ?? {}, null, 2));
  }
  const applyManimParams = () => {
    if (!manim) return;
    try {
      const parsed: unknown = JSON.parse(manimText);
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
        onChangeProps({ ...props, manim: { template: manim.template, params: parsed } });
      }
    } catch {
      // 保持原值，解析失败时不提交
    }
  };

  // 图片 / 视频的来源：素材库引用（media://…）或 URL。Manim 片段的 src 由渲染回填，不在这里改。
  const isMedia = element.type === "image" || element.type === "video";
  const currentSrc = typeof props.src === "string" ? props.src : "";
  const [srcDraft, setSrcDraft] = useState(currentSrc);
  const [prevSrc, setPrevSrc] = useState(currentSrc);
  if (prevSrc !== currentSrc) {
    setPrevSrc(currentSrc);
    setSrcDraft(currentSrc);
  }
  const [picking, setPicking] = useState(false);
  const sourceAsset = isMedia ? assets.find((item) => item.src === currentSrc) : undefined;
  const applySrc = () => {
    const next = srcDraft.trim();
    if (next && next !== currentSrc) setProp("src", next);
    else setSrcDraft(currentSrc);
  };

  return (
    <>
      <div className="rounded-lg border border-line bg-background p-3">
        <div className="mb-3 flex items-center justify-between">
          <span className="font-mono text-xs text-muted">
            {element.id} <span className="text-muted/70">· {element.type}</span>
          </span>
          <div className="flex items-center gap-1">
            <Button size="sm" variant="ghost" onClick={onToggleLock} title={locked ? "解锁元素" : "锁定元素，AI 修改不会改动它"}>
              {locked ? "🔒 已锁定" : "🔓 锁定"}
            </Button>
            <Button size="sm" variant="danger" onClick={onDelete}>
              删除元素
            </Button>
          </div>
        </div>
        {/* 层级：后画的元素盖在先画的上面；贴边时对应的操作禁用。 */}
        <div className="mb-3 flex flex-wrap items-center gap-1 text-xs">
          <span className="mr-1 text-muted">层级 {layerIndex + 1} / {layerCount}</span>
          {(["back", "backward", "forward", "front"] as LayerAction[]).map((action) => (
            <Button key={action} size="sm" variant="ghost" disabled={!canReorder(layerIndex, layerCount, action)} onClick={() => onChangeOrder(action)}>
              {LAYER_LABELS[action]}
            </Button>
          ))}
        </div>
        <div className="grid grid-cols-2 gap-2">
          {isArrow ? (
            <>
              <NumberField label="x1" value={props.x1} onChange={(v) => v !== undefined && setProp("x1", v)} />
              <NumberField label="y1" value={props.y1} onChange={(v) => v !== undefined && setProp("y1", v)} />
              <NumberField label="x2" value={props.x2} onChange={(v) => v !== undefined && setProp("x2", v)} />
              <NumberField label="y2" value={props.y2} onChange={(v) => v !== undefined && setProp("y2", v)} />
              <Field label="箭头">
                <Select value={String(props.head ?? "end")} onChange={(e) => setProp("head", e.target.value)}>
                  <option value="end">终点箭头</option>
                  <option value="none">无箭头（连线）</option>
                  <option value="both">两端箭头</option>
                </Select>
              </Field>
            </>
          ) : (
            <>
              <NumberField label="x" value={props.x} onChange={(v) => v !== undefined && setProp("x", v)} />
              <NumberField label="y" value={props.y} onChange={(v) => v !== undefined && setProp("y", v)} />
              <NumberField label="宽" value={props.width} onChange={(v) => v !== undefined && setProp("width", Math.max(1, v))} />
              <NumberField label="高" value={props.height} onChange={(v) => v !== undefined && setProp("height", Math.max(1, v))} />
            </>
          )}
          <ColorField label="描边 stroke" value={props.stroke} onChange={(v) => setProp("stroke", v)} />
          <ColorField label="填充 fill" value={props.fill} onChange={(v) => setProp("fill", v)} />
          <NumberField label="描边宽度" value={props.strokeWidth} onChange={(v) => setProp("strokeWidth", v)} />
          <NumberField label="不透明度 0~1" value={props.opacity ?? 1} step={0.05} onChange={(v) => v !== undefined && setProp("opacity", Math.min(1, Math.max(0, v)))} />
          {isText ? (
            <>
              <Field label={element.type === "formula" ? "公式（LaTeX 源码，不要加 $）" : "文本"} className="col-span-2">
                <Textarea rows={2} value={String(props.text ?? "")} onChange={(e) => setProp("text", e.target.value)} />
              </Field>
              {element.type === "formula" ? (
                <Field label="公式格式" className="col-span-2" hint="缺省按内容自动识别：含 LaTeX 命令用 KaTeX 排版，否则按纯文本显示">
                  <Select value={typeof props.format === "string" ? props.format : ""} onChange={(e) => setProp("format", e.target.value || undefined)}>
                    <option value="">自动识别</option>
                    <option value="latex">LaTeX（KaTeX 排版）</option>
                    <option value="unicode">Unicode 文本</option>
                  </Select>
                </Field>
              ) : null}
              <FontSizeField label="字号" value={props.fontSize} onChange={(v) => setProp("fontSize", v)} />
              <ColorField label="颜色 color" value={props.color} onChange={(v) => setProp("color", v)} />
              <Field label="字重">
                <Select value={String(props.fontWeight ?? "normal")} onChange={(e) => setProp("fontWeight", e.target.value)}>
                  <option value="normal">normal</option>
                  <option value="medium">medium</option>
                  <option value="bold">bold</option>
                </Select>
              </Field>
              <Field label="对齐">
                <Select value={String(props.align ?? "left")} onChange={(e) => setProp("align", e.target.value)}>
                  <option value="left">左对齐</option>
                  <option value="center">居中</option>
                  <option value="right">右对齐</option>
                </Select>
              </Field>
            </>
          ) : null}
          {element.type === "shape" ? (
            <Field label="形状" className="col-span-2">
              <Select value={String(props.shape ?? "rect")} onChange={(e) => setProp("shape", e.target.value)}>
                <option value="rect">矩形</option>
                <option value="circle">圆</option>
                <option value="ellipse">椭圆</option>
              </Select>
            </Field>
          ) : null}
          <TextField label="标注 label" value={props.label} onChange={(v) => setProp("label", v)} />
          {element.type === "line_chart" ? (
            <LineChartFields
              props={props as unknown as LineChartProps}
              onChangeProps={(next) => onChangeProps(next as unknown as Record<string, unknown>)}
            />
          ) : null}
          {element.type === "matrix" ? (
            <TensorFields
              props={props as unknown as MatrixProps}
              onChangeProps={(next) => onChangeProps(next as unknown as Record<string, unknown>)}
            />
          ) : null}
          {isMedia ? (
            <div className="col-span-2 rounded-lg border border-line bg-panel p-2 text-xs">
              <div className="mb-1 font-medium text-ink">来源</div>
              {manim ? (
                <p className="text-muted">片段由下方的 Manim 模板渲染后自动填入，不需要手动指定。</p>
              ) : (
                <>
                  <Field label="地址（素材库引用或图片 / 视频 URL，失焦后应用）">
                    <Input className="mt-1 font-mono text-[11px]" value={srcDraft} onChange={(e) => setSrcDraft(e.target.value)} onBlur={applySrc} />
                  </Field>
                  <div className="mt-2 flex min-h-8 flex-wrap items-center gap-2">
                    <Button size="sm" variant="secondary" onClick={() => setPicking(true)}>
                      从素材库选择
                    </Button>
                    <span className="text-muted">
                      {sourceAsset ? (
                        <>
                          素材：<span className="text-ink/80">{sourceAsset.name}</span>
                        </>
                      ) : isMediaRef(currentSrc) ? (
                        "素材库里的文件"
                      ) : (
                        "外部地址"
                      )}
                    </span>
                  </div>
                </>
              )}
              {element.type === "image" ? (
                <div className="mt-2">
                  <ImageAnnotationFields
                    props={props as unknown as ImageProps}
                    onChangeProps={(next) => onChangeProps(next as unknown as Record<string, unknown>)}
                    aspectRatioOfSource={assetAspectRatio(sourceAsset ?? {})}
                  />
                </div>
              ) : null}
              {picking ? (
                <AssetPicker
                  assets={assets}
                  kind={element.type === "video" ? "video" : "image"}
                  // 从素材库换图时带上素材的宽高比：图上标注才能对准新图的画面。
                  onPick={(asset) =>
                    onChangeProps({
                      ...props,
                      src: asset.src,
                      ...(element.type === "image" && assetAspectRatio(asset) ? { aspectRatio: assetAspectRatio(asset) } : {}),
                    })
                  }
                  close={() => setPicking(false)}
                />
              ) : null}
            </div>
          ) : null}
          {manim ? (
            <div className="col-span-2 rounded-lg border border-line bg-panel p-2 text-xs">
              <div className="mb-1 font-medium text-ink">Manim 动画片段</div>
              <div className="text-muted">
                模板：<span className="font-mono text-ink/80">{manim.template}</span>
                {!props.src ? <span className="ml-2 text-danger">片段尚未渲染</span> : null}
              </div>
              <Field label="参数（JSON，失焦后应用）">
                <Textarea rows={5} className="mt-1 font-mono text-[11px]" value={manimText} onChange={(e) => setManimText(e.target.value)} onBlur={applyManimParams} />
              </Field>
              <p className="mt-1 text-muted/70">保存分镜时按新参数渲染片段；渲染失败时画面里是占位面板，可在这里重试。</p>
              {onRenderMedia ? (
                <Button size="sm" className="mt-2" loading={busy} disabled={busy} onClick={() => void onRenderMedia()}>
                  立即渲染片段
                </Button>
              ) : null}
            </div>
          ) : null}
        </div>

        <details className="mt-3" open>
          <summary className="cursor-pointer text-xs text-muted">动画（{animations.length}）· JSON，失焦后应用</summary>
          <Textarea rows={Math.min(14, Math.max(4, animText.split("\n").length))} className="mt-2 font-mono text-[11px]" value={animText} onChange={(e) => setAnimText(e.target.value)} onBlur={applyAnimations} />
          {/* 场景级运动基元（camera / track / morph）不属于单个元素：结构化面板编辑全场景的这些动画。 */}
          <details className="mt-2">
            <summary className="cursor-pointer text-xs text-muted">场景动画（镜头 / 参数追踪 / 变形）· 结构化编辑</summary>
            <MotionEditor scene={scene} onChange={onChangeAnimations} />
          </details>
        </details>
      </div>
      <p className="text-xs text-muted/70">提示：拖动选中框四角的手柄可以缩放元素（按住 Shift 锁定宽高比）；更复杂的 props（曲线点、流程图节点等）可通过「AI 修改」用自然语言调整。</p>
    </>
  );
}

// ---------------------------------------------------------------------------
// AI 修改
// ---------------------------------------------------------------------------

function AiTab({
  shot,
  onAiEdit,
  refineJob,
  refineTargetTitle,
  refineUndoable,
  refineCancelling,
  onStartRefine,
  onCancelRefine,
  busy,
  readOnly,
}: {
  shot: Shot;
  onAiEdit: (instruction: string) => Promise<void>;
  refineJob: AiJob | null;
  refineTargetTitle: string | null;
  refineUndoable: boolean;
  refineCancelling: boolean;
  onStartRefine: () => void;
  onCancelRefine: () => void;
  busy: boolean;
  /** 任务进行中：优化面板（含取消）保持可用，AI 修改区只读（Part B §5.4 / §6.2）。 */
  readOnly: boolean;
}) {
  const [instruction, setInstruction] = useState("");
  const [error, setError] = useState<string | null>(null);

  const examples = ["把标题改成红色", "把损失曲线改成蓝色并更粗", "删掉矩阵，增加一段总结文字", "让点移动得慢一些"];

  const submit = async () => {
    if (!instruction.trim()) return;
    setError(null);
    try {
      await onAiEdit(instruction.trim());
      setInstruction("");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  // 任务状态全部从 ai_refine 任务读（Part B §6.2）：不按 shot.id 键控，切走再切回仍在。
  // 结果只在该任务的目标镜头页签里显示；取消入口按设计只在目标镜头的页签可用。
  const refining = refineJob !== null && isJobActive(refineJob);
  const refiningHere = refining && refineJob.target_shot_id === shot.id;
  const refiningElsewhere = refining && refineJob.target_shot_id !== shot.id;
  const outcome = refineJob !== null && !refining && refineJob.target_shot_id === shot.id ? refineOutcome(refineJob) : null;
  const banner = outcome ? refineOutcomeBanner(outcome) : null;
  const summary = outcome && (outcome.kind === "changed" || outcome.kind === "unchanged" || outcome.kind === "partial_kept") ? outcome.result : null;

  return (
    <>
      <div className="rounded-lg border border-line bg-background p-3">
        <div className="mb-1 flex items-center gap-1.5 text-xs font-medium text-ink">
          <Icon name="sparkle" size={13} className="text-accent-ink" />
          AI 优化这一镜
        </div>
        <p className="text-xs leading-relaxed text-muted">
          渲染当前分镜的几帧画面，由视觉模型按可读性、层级、构图与内容一致性评审，再自动修改并复评，直到达标或用完轮次。
          只保留评分更高的版本。真实模型下需要几分钟到十几分钟；优化在后台进行，期间可以切换镜头或浏览，同项目的
          其他修改操作暂时停用，进度与取消见顶栏任务行。
        </p>
        {refiningHere || refiningElsewhere ? (
          <div className="mt-2 rounded-lg border border-line bg-panel px-2.5 py-2 text-xs">
            <div className="flex items-center gap-1.5 font-medium text-ink/80">
              <Spinner className="h-3.5 w-3.5 text-accent-ink" />
              <span>{aiJobRowStepLabel(refineJob, refineTargetTitle ?? shot.title)}</span>
            </div>
            <p className="mt-1 text-muted/70">任务在后台进行，切走再切回状态不丢；完成后结果显示在这里。</p>
          </div>
        ) : null}
        {refiningHere || refiningElsewhere ? (
          refineCancelling ? (
            <Button variant="danger" className="mt-2 w-full" disabled title="已请求取消，等任务结束">
              正在取消…
            </Button>
          ) : refiningHere ? (
            <Button variant="danger" className="mt-2 w-full" onClick={onCancelRefine}>
              取消优化
            </Button>
          ) : (
            <Button variant="primary" className="mt-2 w-full" disabled title="正在优化其他分镜；可在顶栏任务行取消那个任务">
              取消优化
            </Button>
          )
        ) : (
          <Button variant="primary" className="mt-2 w-full" loading={busy} disabled={busy || !shot.scene} onClick={onStartRefine}>
            开始优化
          </Button>
        )}
        {banner ? (
          <div className="mt-2">
            <Alert tone={banner.tone}>{banner.text}</Alert>
          </div>
        ) : null}
        {summary && outcome ? (
          <RefineSummary result={summary} applied={outcome.kind !== "unchanged"} undoable={refineUndoable} />
        ) : null}
      </div>

      <fieldset disabled={readOnly || undefined} className="m-0 space-y-4 border-0 p-0">
        <p className="text-xs text-muted">用自然语言描述要修改的内容，AI 会在当前场景基础上修改并通过 Schema 校验；失败时保留原场景。</p>
        <Textarea rows={5} value={instruction} onChange={(e) => setInstruction(e.target.value)} placeholder="例如：把标题改成红色" />
        <div className="flex flex-wrap gap-1">
          {examples.map((example) => (
            <button
              key={example}
              type="button"
              onClick={() => setInstruction(example)}
              className="rounded-full border border-line px-2 py-0.5 text-xs text-muted hover:bg-hover hover:text-ink"
            >
              {example}
            </button>
          ))}
        </div>
        {error ? <Alert tone="error">{error}</Alert> : null}
        <Button variant="primary" onClick={submit} loading={busy} disabled={busy || !instruction.trim()}>
          应用修改
        </Button>
      </fieldset>
    </>
  );
}

function IssueItem({ issue }: { issue: RefineIssueData }) {
  return (
    <li className="leading-relaxed">
      <span className={cn("mr-1.5 font-medium", issue.severity === "major" ? "text-warning" : "text-muted")}>
        {issue.severity === "major" ? "必须修" : "建议"}
      </span>
      {issue.element_id ? <span className="mr-1 font-mono text-ink/80">{issue.element_id}</span> : null}
      <span className="text-ink/80">{issue.problem}</span>
      {issue.suggestion ? <span className="text-muted"> → {issue.suggestion}</span> : null}
    </li>
  );
}

/** 评分变化、每轮针对的问题，以及最终版本仍可改进的地方。数据来自 ai_refine 任务终态的 result。
 * applied 决定「已应用 / 画面保持原样」一行（补写保留的 changed=false 也算已应用，否则会与
 * 「已保留第 x 轮」横幅自相矛盾）；undoable=false（recovery / 兜底刷新）不承诺可撤销。 */
function RefineSummary({ result, applied, undoable }: { result: RefineResultData; applied: boolean; undoable: boolean }) {
  const delta = result.final_score - result.initial_score;
  const appliedRounds = result.rounds.filter((round) => round.applied).length;
  // 最后一轮没有修改时，它列出的问题与 remaining_issues 是同一批，不重复展示。
  const last = result.rounds.at(-1);
  const showRemaining = result.remaining_issues.length > 0 && !(last && last.issues.length > 0 && !last.applied);
  const shotVersion = typeof (result.shot as { scene_version?: unknown } | undefined)?.scene_version === "number" ? (result.shot as { scene_version: number }).scene_version : null;

  return (
    <div className="mt-3 space-y-3 rounded-lg border border-line bg-panel p-3 text-xs">
      <div className="flex items-baseline gap-1.5">
        <span className="text-muted">评分</span>
        <span className="text-base font-semibold tabular-nums text-ink">{result.initial_score}</span>
        <Icon name="right" size={13} className="translate-y-0.5 text-muted" />
        <span className="text-base font-semibold tabular-nums text-ink">{result.final_score}</span>
        <span className={delta > 0 ? "text-success" : "text-muted"}>{delta > 0 ? `+${delta}` : "持平"}</span>
      </div>
      {result.verdict ? <p className="text-ink/80">{result.verdict}</p> : null}
      <p className="text-muted">
        {applied
          ? `已应用 ${appliedRounds} 轮修改${shotVersion !== null ? `，场景更新到 v${shotVersion}` : ""}${undoable ? "，可撤销。" : "。"}`
          : "画面保持原样，原因见下方说明。"}
      </p>

      {result.rounds.map((round) =>
        // 未修改的轮次即使没有问题也展示：note 说明了原因（已达标 / 无可执行问题 / 校验失败 / 被拒绝）。
        round.issues.length === 0 && round.applied ? null : (
          <div key={round.index}>
            <div className="mb-1 font-medium text-ink">
              第 {round.index} 轮 · {round.score_before} 分{round.applied ? "" : " · 未修改"}
            </div>
            {round.issues.length > 0 ? (
              <ul className="space-y-1.5">
                {round.issues.map((issue, i) => (
                  <IssueItem key={i} issue={issue} />
                ))}
              </ul>
            ) : null}
            <p className="mt-1 text-muted/70">{round.note}</p>
          </div>
        ),
      )}

      {showRemaining ? (
        <div>
          <div className="mb-1 font-medium text-ink">仍可改进</div>
          <ul className="space-y-1.5">
            {result.remaining_issues.map((issue, i) => (
              <IssueItem key={i} issue={issue} />
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  );
}

// ---------------------------------------------------------------------------
// 字幕
// ---------------------------------------------------------------------------

/**
 * 操作历史与版本快照（PRD §5.6.5）。
 * - 操作历史：本次会话里的每一步编辑，可以跳到任意一步之后的状态（相当于连续撤销 / 重做）；
 * - 版本快照：服务端为每次修改保留的场景版本（AI 生成、AI 修改、手动编辑、应用样式……），可以恢复到任意版本。
 *   恢复本身也会记一条版本，所以恢复可以再被撤销。
 */
function HistoryTab({
  shot,
  entries,
  onJump,
  onRestore,
  busy,
}: {
  shot: Shot;
  entries: HistoryEntry[];
  onJump: (index: number) => void;
  onRestore: (version: number) => Promise<void>;
  busy: boolean;
}) {
  const [versions, setVersions] = useState<SceneVersionSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [restoring, setRestoring] = useState<number | null>(null);

  // 版本号变了（任何来源的修改）就重新拉取版本列表。
  useEffect(() => {
    let cancelled = false;
    api
      .listShotVersions(shot.id)
      .then((list) => {
        if (cancelled) return;
        setVersions(list);
        setError(null);
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : String(err));
      });
    return () => {
      cancelled = true;
    };
  }, [shot.id, shot.scene_version]);

  const position = entries.filter((entry) => entry.done).length;
  const ordered = [...entries].reverse();

  return (
    <>
      <div className="rounded-lg border border-line bg-background p-3">
        <div className="mb-1 flex items-center justify-between text-xs font-medium text-ink">
          <span>操作历史（本次会话）</span>
          <span className="font-normal text-muted">{position} / {entries.length} 步</span>
        </div>
        <p className="mb-2 text-xs leading-relaxed text-muted">点击任意一步，回到那一步做完之后的状态；之后被撤销的步骤会变成可重做。</p>
        {ordered.length === 0 ? <p className="text-xs text-muted/70">还没有编辑操作。</p> : null}
        <ol className="space-y-1">
          <li>
            <button
              type="button"
              disabled={position === 0 || busy}
              onClick={() => onJump(0)}
              className={cn("w-full rounded px-2 py-1 text-left text-xs", position === 0 ? "bg-selected text-ink" : "text-muted hover:bg-hover")}
            >
              最初
            </button>
          </li>
          {ordered.map((entry) => (
            <li key={entry.index}>
              <button
                type="button"
                disabled={busy}
                onClick={() => onJump(entry.index)}
                className={cn("w-full rounded px-2 py-1 text-left text-xs", entry.index === position ? "bg-selected text-ink" : entry.done ? "text-ink/80 hover:bg-hover" : "text-muted/60 hover:bg-hover")}
              >
                <span className="mr-2 font-mono text-muted/70">#{entry.index}</span>
                {entry.label}
                {entry.done ? null : <span className="ml-2 text-muted/60">已撤销</span>}
              </button>
            </li>
          ))}
        </ol>
      </div>

      <div className="rounded-lg border border-line bg-background p-3">
        <div className="mb-1 text-xs font-medium text-ink">版本快照</div>
        <p className="mb-2 text-xs leading-relaxed text-muted">
          每次修改都会保留一个场景版本，刷新或换个会话也还在。恢复的是场景与它的布局，不改动旁白、配音与字幕。
        </p>
        {error ? <Alert tone="error">{error}</Alert> : null}
        {versions === null && !error ? <p className="text-xs text-muted/70">加载中…</p> : null}
        <ol className="space-y-1.5">
          {(versions ?? []).map((item) => {
            const current = item.version === shot.scene_version;
            return (
              <li key={item.version} className={cn("flex items-start gap-2 rounded-lg border border-line bg-panel p-2 text-xs", current && "border-accent/40")}>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-x-2">
                    <span className="font-mono font-medium text-ink">v{item.version}</span>
                    <span className="text-muted">{item.source_label}</span>
                    <span className="ml-auto text-muted/70">{relativeTime(item.created_at)}</span>
                  </div>
                  <div className="mt-0.5 truncate text-muted">
                    {item.note ? <span className="text-ink/80">{item.note}</span> : null}
                    <span className="font-mono">{item.element_count} 个元素</span>
                    {item.note ? <span className="ml-2 font-mono" /> : null}
                  </div>
                </div>
                {current ? (
                  <span className="shrink-0 text-accent-ink">当前</span>
                ) : (
                  <Button
                    size="sm"
                    variant="secondary"
                    loading={restoring === item.version}
                    disabled={busy}
                    onClick={() => {
                      setRestoring(item.version);
                      onRestore(item.version)
                        .catch((err: unknown) => setError(err instanceof Error ? err.message : String(err)))
                        .finally(() => setRestoring(null));
                    }}
                  >
                    恢复
                  </Button>
                )}
              </li>
            );
          })}
        </ol>
      </div>
    </>
  );
}

/** 字幕样式的颜色输入：本地草稿，失焦才提交（输入过程中间态往往不是合法颜色）。 */
function StyleColorInput({ label, value, onSubmit }: { label: string; value: string | null | undefined; onSubmit: (text: string) => void }) {
  const [draft, setDraft] = useState(value ?? "");
  const [prev, setPrev] = useState(value);
  if (prev !== value) {
    setPrev(value);
    setDraft(value ?? "");
  }
  return (
    <label className="block text-xs text-muted">
      <span className="mb-1 block">{label}</span>
      <Input
        value={draft}
        placeholder="令牌名或 #RRGGBB"
        onChange={(e) => setDraft(e.target.value)}
        onBlur={() => {
          const text = draft.trim();
          if (text !== (value ?? "")) onSubmit(text);
        }}
      />
    </label>
  );
}

/**
 * 字幕样式（项目级）：位置 / 字体 / 颜色 / 字号 / 描边 / 关键词高亮 / 动画（PRD §5.7.2）。
 * onChange 只传被改动的字段（undefined / null 表示恢复该字段的缺省值），宿主负责与项目上
 * 已保存的值合并——连续快速改多个字段时，每个请求都基于服务器最新值，不会互相覆盖。
 */
function SubtitleStyleFields({ style, onChange }: { style: SubtitleStyleData; onChange: (patch: SubtitleStyleData) => void }) {
  return (
    <div className="rounded-lg border border-line bg-background p-3">
      <div className="mb-2 flex items-center justify-between">
        <span className="text-xs font-medium text-muted">字幕样式</span>
        <button
          type="button"
          className="rounded px-2 py-1 text-xs text-accent-ink hover:bg-selected"
          onClick={() => onChange({})}
        >
          恢复默认
        </button>
      </div>
      <div className="grid grid-cols-2 gap-2">
        {/* 位置说明放控件下方的小字（title 同步保留）：行内 hint 在半列宽里必折行会把控件压低错位，
            纯 title 对触屏 / 键盘用户不可见。 */}
        <Field label="位置">
          <Select
            value={style.position ?? "bottom"}
            title="顶部贴安全区上缘，会与镜头标题同区：适合没有标题的画面"
            onChange={(e) => onChange({ position: e.target.value === "top" ? "top" : undefined })}
          >
            <option value="bottom">底部（默认）</option>
            <option value="top">顶部</option>
          </Select>
          <span className="mt-1 block text-[11px] leading-4 text-muted/70">顶部贴安全区，适合无标题画面</span>
        </Field>
        <Field label="字体">
          <Select value={style.font ?? "sans"} onChange={(e) => onChange({ font: e.target.value === "serif" ? "serif" : undefined })}>
            <option value="sans">黑体系（默认）</option>
            <option value="serif">宋体系</option>
          </Select>
        </Field>
        <StyleColorInput label="文字颜色" value={style.color} onSubmit={(text) => onChange({ color: text || undefined })} />
        <Field label="字号（px）">
          <Input
            type="number"
            min={16}
            max={96}
            value={style.size ?? ""}
            placeholder="默认 40"
            onChange={(e) => onChange({ size: e.target.value === "" ? undefined : Math.max(16, Math.min(96, Number(e.target.value) || 40)) })}
          />
        </Field>
        <StyleColorInput label="描边颜色" value={style.strokeColor} onSubmit={(text) => onChange({ strokeColor: text || null })} />
        <Field label="描边宽度（px）">
          <Input
            type="number"
            min={0}
            max={8}
            step={0.5}
            value={style.strokeWidth ?? ""}
            placeholder="默认 3"
            onChange={(e) => onChange({ strokeWidth: e.target.value === "" ? undefined : Math.max(0, Math.min(8, Number(e.target.value) || 3)) })}
          />
        </Field>
        <StyleColorInput label="高亮颜色" value={style.highlightColor} onSubmit={(text) => onChange({ highlightColor: text || undefined })} />
        <Field label="动画">
          <Select
            value={style.animation ?? "none"}
            onChange={(e) => onChange({ animation: e.target.value === "none" ? undefined : (e.target.value as "fade" | "rise") })}
          >
            <option value="none">无（默认）</option>
            <option value="fade">淡入</option>
            <option value="rise">升起</option>
          </Select>
        </Field>
      </div>
      <Field label="高亮关键词" hint="逗号分隔；出现在字幕里就整词染色，最多 12 个">
        <Input
          value={(style.highlightWords ?? []).join("，")}
          placeholder="例如：梯度，学习率"
          onChange={(e) =>
            onChange({
              highlightWords: e.target.value
                .split(/[,，]/)
                .map((word) => word.trim())
                .filter(Boolean),
            })
          }
        />
      </Field>
    </div>
  );
}

function SubtitlesTab({
  shot,
  onChangeSubtitles,
  style,
  onChangeStyle,
}: {
  shot: Shot;
  onChangeSubtitles: (cues: SubtitleCue[]) => void;
  style: SubtitleStyleData | null;
  onChangeStyle?: (patch: SubtitleStyleData) => void;
}) {
  const cues = shot.subtitles ?? [];
  const update = (index: number, patch: Partial<SubtitleCue>) => onChangeSubtitles(cues.map((c, i) => (i === index ? { ...c, ...patch } : c)));
  return (
    <>
      {onChangeStyle ? <SubtitleStyleFields style={style ?? {}} onChange={onChangeStyle} /> : null}
      <p className="text-xs text-muted">
        配音时自动按旁白切分；可以单独修改文字和时间。{shot.has_audio ? "" : "（尚未配音，暂无字幕）"}
      </p>
      {cues.length === 0 ? <p className="text-xs text-muted/70">暂无字幕条目。</p> : null}
      <div className="space-y-2">
        {cues.map((cue, index) => (
          <div key={index} className="rounded-lg border border-line bg-background p-2">
            <Input value={cue.text} onChange={(e) => update(index, { text: e.target.value })} />
            <div className="mt-2 grid grid-cols-2 gap-2">
              <Field label="开始">
                <Input type="number" step={0.05} value={cue.start} onChange={(e) => update(index, { start: Number(e.target.value) })} />
              </Field>
              <Field label="结束">
                <Input type="number" step={0.05} value={cue.end} onChange={(e) => update(index, { end: Number(e.target.value) })} />
              </Field>
            </div>
          </div>
        ))}
      </div>
      <Button
        size="sm"
        onClick={() => {
          const last = cues[cues.length - 1];
          const start = last ? last.end : 0;
          onChangeSubtitles([...cues, { start, end: start + 2, text: "新字幕" }]);
        }}
      >
        + 添加字幕
      </Button>
    </>
  );
}
