"use client";

import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Modal } from "@/components/modal";
import { Icon } from "@/components/icon";
import { BriefFieldLabel } from "@/components/brief-field";
import { StringListEditor } from "@/components/list-editor";
import { Alert, Button, Input, Select, Textarea, iconButton } from "@/components/ui";
import { api, friendlyMessage } from "@/lib/api";
import { MAX_FOCUS_POINTS, TONES, briefDiffers, briefDraftOf, emptyBrief, sanitizeBrief, type BriefDraft } from "@/lib/brief";
import { MAX_LIST_ITEMS, MAX_OUTLINE_ITEMS, MAX_TARGET_DURATION, MIN_TARGET_DURATION, PLAN_SECTION_LABELS, clampDuration, mergeSection, planDiffers, sanitizePlan } from "@/lib/plan";
import type { BriefField, Plan, PlanOutlineItem, PlanSection, Project, ProjectDetail } from "@/lib/types";
import { cn } from "@/lib/utils";

/** idle：没有要保存的改动；saved：刚保存成功；error：上一次保存失败。「待保存」由 dirty 推导，不单独存。 */
type SaveState = "idle" | "saving" | "saved" | "error";

interface PlanDialogProps {
  project: ProjectDetail;
  /** 工作台里正在进行的操作（AI 重写策划不能与它同时跑）。 */
  busy: string | null;
  /** AI 任务进行中（设计 §7）：策划编辑与分部重新生成保持禁用（界面简化，非数据竞态）。 */
  readOnly?: boolean;
  close: () => void;
  /** 策划生成或保存之后：把服务端返回的项目合回工作台（分镜以工作台为准）。 */
  onProject: (project: Project) => void;
  /** 关闭弹窗后才发现的保存失败，交给工作台顶部的错误条。 */
  onSaveError: (message: string) => void;
}

const REGEN_HINTS: Record<PlanSection, string> = {
  title: "≤ 20 字",
  core_points: "3~5 条",
  narrative_logic: "为什么按这个顺序讲、各部分怎样承接",
  outline: "按讲述顺序",
  visual_suggestions: "在哪一段、用什么画面说明什么",
  hook: "前 3 秒如何吸引观众",
};

/**
 * 策划编辑（PRD §5.2.2）：八项内容都可以直接改，也可以让 AI 只重写其中某一部分。
 * 改动自动保存。顶部的「创作要求」（受众、时长、表达方式、内容重点）是策划与脚本的依据，
 * 和策划在同一个面板里编辑：受众与时长是项目 / 策划字段，表达方式与内容重点存进项目的 brief。
 */
export function PlanDialog({ project, busy, readOnly = false, close, onProject, onSaveError }: PlanDialogProps) {
  const [draft, setDraft] = useState<Plan | null>(project.plan);
  const [saved, setSaved] = useState<Plan | null>(project.plan);
  const [audience, setAudience] = useState(project.audience ?? "");
  const [savedAudience, setSavedAudience] = useState(project.audience ?? "");
  const [brief, setBrief] = useState<BriefDraft>(() => briefDraftOf(project));
  const [savedBrief, setSavedBrief] = useState<BriefDraft>(() => briefDraftOf(project));
  const [saveState, setSaveState] = useState<SaveState>("idle");
  const [saveError, setSaveError] = useState<string | null>(null);
  const [regenerating, setRegenerating] = useState<"all" | PlanSection | null>(null);
  const [error, setError] = useState<string | null>(null);
  // 本弹窗已经采纳过的项目策划 / 受众。工作台回传的是别的内容（例如别处重新生成了策划）时才重置草稿，
  // 用户正在输入的内容不会因为一次保存回显而丢掉。
  const [adopted, setAdopted] = useState(() => ({ plan: project.plan, audience: project.audience ?? "", brief: project.brief, origins: project.origins }));
  // 保存请求的序号：后发先至时丢掉过期的响应，避免把较旧的策划写回工作台。
  const requestSeq = useRef(0);

  const currentAudience = project.audience ?? "";
  if (project.plan !== adopted.plan || currentAudience !== adopted.audience || project.brief !== adopted.brief || project.origins !== adopted.origins) {
    setAdopted({ plan: project.plan, audience: currentAudience, brief: project.brief, origins: project.origins });
    setDraft(project.plan);
    setSaved(project.plan);
    setAudience(currentAudience);
    setSavedAudience(currentAudience);
    setBrief(briefDraftOf(project));
    setSavedBrief(briefDraftOf(project));
  }

  const dirty =
    draft !== null && (planDiffers(saved, draft) || audience.trim() !== savedAudience.trim() || briefDiffers(savedBrief, brief));

  const adopt = useCallback((next: Project) => {
    const nextAudience = next.audience ?? "";
    setAdopted({ plan: next.plan, audience: nextAudience, brief: next.brief, origins: next.origins });
    setSaved(next.plan);
    setSavedAudience(nextAudience);
    setSavedBrief(briefDraftOf(next));
    onProject(next);
  }, [onProject]);

  const persist = useCallback(
    async (plan: Plan, targetAudience: string, requirements: BriefDraft) => {
      const seq = (requestSeq.current += 1);
      setSaveState("saving");
      const next = await api.updateProject(project.id, {
        plan: sanitizePlan(plan),
        audience: targetAudience.trim() || null,
        // 创作要求一起保存：受众与时长就是上面这两份，表达方式、内容重点与各字段的来源存进 brief。
        brief: sanitizeBrief({
          ...emptyBrief(),
          ...requirements,
          topic: project.topic,
          audience: targetAudience,
          target_duration: plan.target_duration,
        }),
        origins: requirements.origins,
      });
      if (seq !== requestSeq.current) return null;
      adopt(next);
      setSaveState("saved");
      setSaveError(null);
      return next;
    },
    [project.id, project.topic, adopt],
  );

  // 自动保存：停顿 600ms 后提交。关闭弹窗时若有未保存的改动，由 closeNow 立即提交。
  useEffect(() => {
    if (!draft || !dirty) return;
    const timer = setTimeout(() => {
      persist(draft, audience, brief).catch((err: unknown) => {
        setSaveState("error");
        setSaveError(friendlyMessage(err).message);
      });
    }, 600);
    return () => clearTimeout(timer);
  }, [draft, audience, brief, dirty, persist]);

  const regenerate = async (section: "all" | PlanSection) => {
    if (section === "all" && draft && !window.confirm("重新生成会覆盖当前策划的全部内容（包括你改过的部分），继续？")) return;
    setRegenerating(section);
    setError(null);
    try {
      // AI 重写是在已保存的策划上进行的：先把没保存的改动落库。
      if (dirty && draft) await persist(draft, audience, brief);
      const next =
        section === "all"
          ? await api.generatePlan(project.id, { target_duration: clampDuration(draft?.target_duration ?? 60) })
          : await api.generatePlan(project.id, { section });
      const plan = next.plan;
      if (plan === null) throw new Error("AI 没有返回策划内容");
      adopt(next);
      // 只重写了一个部分：草稿里其它部分保留（可能还有没保存的改动），随后由自动保存提交合并后的内容。
      setDraft((current) => (section === "all" || current === null ? plan : mergeSection(current, section, plan[section])));
      setSaveState("saved");
    } catch (err: unknown) {
      setError(friendlyMessage(err).message);
    } finally {
      setRegenerating(null);
    }
  };

  const closeNow = () => {
    if (draft && dirty) {
      // 不等保存完成就关：失败时工作台已经看不到这个弹窗，错误交给顶部的错误条。
      persist(draft, audience, brief).catch((err: unknown) => onSaveError(`策划保存失败：${friendlyMessage(err).message}`));
    }
    close();
  };

  // 只读时所有编辑入口静默忽略：不产生 dirty，就不会触发关闭时的补存或自动保存。
  const update = (patch: Partial<Plan>) => {
    if (readOnly) return;
    setDraft((current) => (current ? { ...current, ...patch } : current));
  };
  // 改了创作要求里的某一项：值以用户为准，来源记为「你填写」（受众与时长只在这里改来源，值在各自的输入框里）。
  const markGiven = (field: BriefField) => {
    if (readOnly) return;
    setBrief((current) => ({ ...current, origins: { ...current.origins, [field]: "explicit" } }));
  };
  const editBrief = (patch: Partial<Pick<BriefDraft, "tone" | "focus_points">>) => {
    if (readOnly) return;
    const field = Object.keys(patch)[0] as BriefField;
    setBrief((current) => ({ ...current, ...patch, origins: { ...current.origins, [field]: "explicit" } }));
  };
  // 只读（AI 任务进行中）时重生成按钮一并停用（设计 §7 界面简化）。
  const lock = busy !== null || regenerating !== null || readOnly;

  return (
    <Modal title="策划" close={closeNow} size="wide">
      <div className="space-y-3">
        <section aria-label="创作要求" className="rounded-xl border border-line bg-background p-3">
          <h3 className="mb-2 text-sm font-medium text-ink">
            创作要求
            <span className="ml-1.5 text-xs font-normal text-muted">策划与脚本都按它来写，改动自动保存</span>
          </h3>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <label className="text-sm text-muted">
              <BriefFieldLabel label="目标受众" origin={brief.origins.audience} />
              <Input
                value={audience}
                placeholder="例如：机器学习初学者"
                disabled={readOnly}
                onChange={(event) => {
                  setAudience(event.target.value);
                  markGiven("audience");
                }}
              />
            </label>
            <label className="text-sm text-muted">
              <BriefFieldLabel label="预计时长（秒）" origin={brief.origins.target_duration} />
              <Input
                type="number"
                min={MIN_TARGET_DURATION}
                max={MAX_TARGET_DURATION}
                value={draft?.target_duration ?? 60}
                disabled={!draft || readOnly}
                onChange={(event) => {
                  update({ target_duration: Number(event.target.value) });
                  markGiven("target_duration");
                }}
                onBlur={() => draft && update({ target_duration: clampDuration(draft.target_duration) })}
              />
            </label>
            <label className="text-sm text-muted">
              <BriefFieldLabel label="表达方式" origin={brief.origins.tone} />
              <Select value={brief.tone} disabled={readOnly} onChange={(event) => editBrief({ tone: event.target.value })}>
                {TONES.map((tone) => (
                  <option key={tone} value={tone}>
                    {tone}
                  </option>
                ))}
              </Select>
            </label>
          </div>
          <div className="mt-3 text-sm text-muted">
            <BriefFieldLabel label="内容重点" origin={brief.origins.focus_points} />
            <StringListEditor
              label="内容重点"
              items={brief.focus_points}
              placeholder="一句话说一条要讲清的重点"
              addLabel="添加一条重点"
              maxItems={MAX_FOCUS_POINTS}
              disabled={lock}
              onChange={(focus_points) => editBrief({ focus_points })}
            />
          </div>
        </section>

        {draft ? (
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-sm font-medium text-ink">策划内容</h3>
            <Button size="sm" loading={regenerating === "all"} disabled={lock} onClick={() => void regenerate("all")}>
              <Icon name="sparkle" size={14} />
              全部重新生成
            </Button>
          </div>
        ) : null}

        {error ? (
          <Alert>
            <pre className="whitespace-pre-wrap font-sans">{error}</pre>
          </Alert>
        ) : null}

        {draft ? (
          <>
            <Section title={PLAN_SECTION_LABELS.title} hint={REGEN_HINTS.title} busy={lock} regenerating={regenerating === "title"} onRegenerate={() => void regenerate("title")}>
              <Input value={draft.title} aria-label={PLAN_SECTION_LABELS.title} disabled={readOnly} onChange={(event) => update({ title: event.target.value })} />
            </Section>

            <Section title={PLAN_SECTION_LABELS.core_points} hint={REGEN_HINTS.core_points} busy={lock} regenerating={regenerating === "core_points"} onRegenerate={() => void regenerate("core_points")}>
              <StringListEditor label={PLAN_SECTION_LABELS.core_points} items={draft.core_points} placeholder="一句话说一条核心观点" addLabel="添加一条观点" maxItems={MAX_LIST_ITEMS} disabled={lock} onChange={(core_points) => update({ core_points })} />
            </Section>

            <Section title={PLAN_SECTION_LABELS.narrative_logic} hint={REGEN_HINTS.narrative_logic} busy={lock} regenerating={regenerating === "narrative_logic"} onRegenerate={() => void regenerate("narrative_logic")}>
              <Textarea rows={4} aria-label={PLAN_SECTION_LABELS.narrative_logic} value={draft.narrative_logic} disabled={readOnly} onChange={(event) => update({ narrative_logic: event.target.value })} />
            </Section>

            <Section title={PLAN_SECTION_LABELS.outline} hint={REGEN_HINTS.outline} busy={lock} regenerating={regenerating === "outline"} onRegenerate={() => void regenerate("outline")}>
              <OutlineList items={draft.outline} disabled={lock} onChange={(outline) => update({ outline })} />
            </Section>

            <Section title={PLAN_SECTION_LABELS.visual_suggestions} hint={REGEN_HINTS.visual_suggestions} busy={lock} regenerating={regenerating === "visual_suggestions"} onRegenerate={() => void regenerate("visual_suggestions")}>
              <StringListEditor label={PLAN_SECTION_LABELS.visual_suggestions} items={draft.visual_suggestions} placeholder="例如：核心原理段用一条损失曲线标注当前点与负梯度方向" addLabel="添加一条建议" maxItems={MAX_LIST_ITEMS} disabled={lock} onChange={(visual_suggestions) => update({ visual_suggestions })} />
            </Section>

            <Section title={PLAN_SECTION_LABELS.hook} hint={REGEN_HINTS.hook} busy={lock} regenerating={regenerating === "hook"} onRegenerate={() => void regenerate("hook")}>
              <Textarea rows={3} aria-label={PLAN_SECTION_LABELS.hook} value={draft.hook} disabled={readOnly} onChange={(event) => update({ hook: event.target.value })} />
            </Section>

            <div className="flex flex-wrap items-center gap-2 pt-1 text-xs">
              <SaveStatus state={dirty && (saveState === "idle" || saveState === "saved") ? "pending" : saveState} />
              {saveState === "error" ? (
                <span className="text-danger" role="alert">
                  保存失败：{saveError}
                </span>
              ) : null}
              <span className="ml-auto text-muted/70">
                改动自动保存。策划与创作要求的修改不会自动改写已有分镜；要让脚本跟着变，点「生成脚本」按当前策划重新拆分镜头。
              </span>
            </div>
          </>
        ) : (
          <div className="rounded-xl border border-dashed border-line p-6 text-center text-sm leading-relaxed text-muted">
            还没有策划。让 AI 根据主题生成一份，再按需修改，或只重新生成其中某一部分。
            <div className="mt-3">
              <Button variant="primary" loading={regenerating === "all"} disabled={lock} onClick={() => void regenerate("all")}>
                生成策划
              </Button>
            </div>
          </div>
        )}
      </div>
    </Modal>
  );
}

function Section({
  title,
  hint,
  busy,
  regenerating,
  onRegenerate,
  children,
}: {
  title: string;
  hint?: string;
  busy: boolean;
  regenerating: boolean;
  onRegenerate: () => void;
  children: ReactNode;
}) {
  return (
    <section className="rounded-xl border border-line bg-background p-3">
      <div className="mb-2 flex items-center justify-between gap-2">
        <h3 className="text-sm font-medium text-ink">
          {title}
          {hint ? <span className="ml-1.5 text-xs font-normal text-muted">{hint}</span> : null}
        </h3>
        <button
          type="button"
          disabled={busy}
          onClick={onRegenerate}
          aria-label={`重新生成${title}`}
          className={cn(
            "inline-flex min-h-8 items-center gap-1 rounded-md px-2 text-xs font-medium text-accent-ink transition-colors hover:bg-selected disabled:opacity-40",
            regenerating && "animate-pulse",
          )}
        >
          <Icon name="sparkle" size={13} />
          {regenerating ? "重新生成中…" : "重新生成"}
        </button>
      </div>
      {children}
    </section>
  );
}

function OutlineList({ items, disabled, onChange }: { items: PlanOutlineItem[]; disabled: boolean; onChange: (items: PlanOutlineItem[]) => void }) {
  const update = (index: number, patch: Partial<PlanOutlineItem>) => onChange(items.map((item, i) => (i === index ? { ...item, ...patch } : item)));
  return (
    <div className="space-y-1.5">
      {items.map((item, index) => (
        <div key={index} className="flex items-center gap-2">
          <span className="w-5 shrink-0 text-right font-mono text-xs text-muted">{index + 1}</span>
          <Input
            className="w-40 shrink-0 truncate"
            value={item.title}
            aria-label={`第 ${index + 1} 段标题`}
            placeholder="这一段的标题"
            title={item.title}
            onChange={(event) => update(index, { title: event.target.value })}
          />
          <Input
            className="truncate"
            value={item.goal}
            aria-label={`第 ${index + 1} 段目标`}
            placeholder="这一段要让观众明白什么"
            title={item.goal}
            onChange={(event) => update(index, { goal: event.target.value })}
          />
          <button type="button" className={iconButton} aria-label={`删除第 ${index + 1} 段`} onClick={() => onChange(items.filter((_, i) => i !== index))}>
            <Icon name="close" size={14} />
          </button>
        </div>
      ))}
      <button
        type="button"
        disabled={disabled || items.length >= MAX_OUTLINE_ITEMS}
        onClick={() => onChange([...items, { title: "", goal: "" }])}
        className="rounded-md px-2 py-1 text-xs text-accent-ink hover:bg-selected disabled:opacity-40"
      >
        + 添加一段
      </button>
    </div>
  );
}

function SaveStatus({ state }: { state: SaveState | "pending" }) {
  switch (state) {
    case "pending":
      return <span className="text-muted">有未保存的改动…</span>;
    case "saving":
      return <span className="text-muted">保存中…</span>;
    case "saved":
      return <span className="text-success">已保存</span>;
    case "error":
      return null;
    default:
      return <span className="text-muted/70">尚无改动</span>;
  }
}

/** 左栏「策划」页签：只读摘要，让人在调分镜时随时能看到全片的思路；点「编辑」打开策划弹窗。 */
export function PlanSummary({
  project,
  onEdit,
  onSaveTemplate,
}: {
  project: ProjectDetail;
  onEdit: () => void;
  /** 把修改后的项目结构另存为自定义内容模板（PRD §6）；不传则不显示入口。 */
  onSaveTemplate?: (name: string) => Promise<void>;
}) {
  const plan = project.plan;
  const [templateName, setTemplateName] = useState("");
  const [savingTemplate, setSavingTemplate] = useState(false);
  return (
    <div className="flex h-full flex-col rounded-xl border border-line bg-panel p-3 text-xs">
      <div className="mb-2 flex items-center justify-between px-1">
        <span className="text-base font-bold">策划</span>
        <button type="button" className="rounded-lg px-2 py-1.5 text-xs font-medium text-accent-ink hover:bg-selected" onClick={onEdit}>
          编辑策划
        </button>
      </div>
      {plan === null ? (
        <p className="px-1 py-6 text-center leading-relaxed text-muted">
          还没有策划。点「生成策划」让 AI 起草，再按需修改或只重新生成某一部分。
        </p>
      ) : (
        <div className="min-h-0 flex-1 space-y-3 overflow-y-auto pr-1">
          <div className="px-1">
            <div className="text-sm font-medium text-ink">{plan.title || "未命名视频"}</div>
            <div className="mt-0.5 text-muted">
              {project.audience || "通用技术受众"}
              {project.brief?.tone ? ` · ${project.brief.tone}` : ""} · 约 {plan.target_duration} 秒
            </div>
          </div>
          <SummaryBlock title={PLAN_SECTION_LABELS.hook}>
            <p className="leading-relaxed text-muted">{plan.hook || "—"}</p>
          </SummaryBlock>
          <SummaryBlock title={PLAN_SECTION_LABELS.core_points}>
            <ol className="list-decimal space-y-0.5 pl-4 text-muted">
              {plan.core_points.map((point, index) => (
                <li key={index}>{point}</li>
              ))}
            </ol>
          </SummaryBlock>
          <SummaryBlock title={PLAN_SECTION_LABELS.outline}>
            <ol className="list-decimal space-y-0.5 pl-4">
              {plan.outline.map((item, index) => (
                <li key={index}>
                  <span className="text-ink/80">{item.title}</span>
                  {item.goal ? <span className="text-muted"> — {item.goal}</span> : null}
                </li>
              ))}
            </ol>
          </SummaryBlock>
          {plan.narrative_logic ? (
            <SummaryBlock title={PLAN_SECTION_LABELS.narrative_logic}>
              <p className="whitespace-pre-line leading-relaxed text-muted">{plan.narrative_logic}</p>
            </SummaryBlock>
          ) : null}
          {plan.visual_suggestions.length > 0 ? (
            <SummaryBlock title={PLAN_SECTION_LABELS.visual_suggestions}>
              <ul className="list-disc space-y-0.5 pl-4 text-muted">
                {plan.visual_suggestions.map((item, index) => (
                  <li key={index}>{item}</li>
                ))}
              </ul>
            </SummaryBlock>
          ) : null}
          {onSaveTemplate ? (
            <div className="rounded-lg border border-line bg-background p-2">
              <div className="flex items-center gap-2">
                <input
                  value={templateName}
                  onChange={(e) => setTemplateName(e.target.value)}
                  placeholder="模板名字"
                  aria-label="模板名字"
                  className="min-h-8 w-full rounded-md border border-line bg-background px-2 text-xs text-ink placeholder:text-muted"
                />
                <button
                  type="button"
                  className="shrink-0 rounded-md px-2 py-1.5 text-xs font-medium text-accent-ink hover:bg-selected disabled:opacity-40"
                  disabled={!templateName.trim() || savingTemplate}
                  onClick={async () => {
                    setSavingTemplate(true);
                    try {
                      await onSaveTemplate(templateName.trim());
                      setTemplateName("");
                    } finally {
                      setSavingTemplate(false);
                    }
                  }}
                >
                  另存为模板
                </button>
              </div>
              <p className="mt-1 text-muted">把这份策划的大纲结构存成自定义模板，新建项目时可以选用。</p>
            </div>
          ) : null}
        </div>
      )}
    </div>
  );
}

function SummaryBlock({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="px-1">
      <div className="mb-1 font-medium text-ink/90">{title}</div>
      {children}
    </div>
  );
}
