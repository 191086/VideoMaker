"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { api, ApiError, describeError, friendlyMessage } from "@/lib/api";
import type { TemplateInfo } from "@/lib/types";
import {
  BRIEF_FIELD_LABELS,
  INPUT_KINDS,
  MAX_FOCUS_POINTS,
  MAX_TARGET_DURATION,
  MIN_TARGET_DURATION,
  SUPPORTED_RATIOS,
  TONES,
  clampDuration,
  extractionInput,
  mergeExtraction,
  initialBrief,
  readFileAsText,
  sanitizeBrief,
  setBriefField,
  type Origins,
} from "@/lib/brief";
import type { Brief, BriefField, FieldOrigin, InputKind, Project } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Icon } from "@/components/icon";
import { BriefFieldLabel } from "@/components/brief-field";
import { StringListEditor } from "@/components/list-editor";
import type { Template } from "./templates";
import { Modal } from "./modal";
import { Alert, Button, Field, Input, Select, Textarea } from "./ui";
import { DEFAULT_SETTINGS, useSettings } from "@/lib/settings";

export function CreateProjectDialog({
  template,
  close,
  onCreated,
}: {
  template: Template | null;
  close: () => void;
  onCreated?: (project: Project) => void;
}) {
  const router = useRouter();
  const [kind, setKind] = useState<InputKind>("topic");
  const [content, setContent] = useState("");
  const [name, setName] = useState(template?.name ?? "");
  const { settings } = useSettings();
  // 内容模板（PRD §6）：决定策划 outline 的骨架；自定义模板可删除。
  const [templates, setTemplates] = useState<TemplateInfo[]>([]);
  const [templateKey, setTemplateKey] = useState("");
  // 叙事节拍模板（PRD 第三阶段）：内容模板管「讲什么」，这个管「如何揭示」。与后端 NARRATIVE_PATTERNS 一致。
  const [narrativePattern, setNarrativePattern] = useState("");
  const NARRATIVE_PATTERNS: { key: string; label: string; use: string; beats: string[] }[] = [
    { key: "puzzle", label: "谜题型", use: "结论反直觉 / 现象需要解释", beats: ["谜题", "线索", "反转", "原理", "收束"] },
    { key: "derivation", label: "推导型", use: "公式 / 定理类内容", beats: ["起点", "第一步", "展开", "结论", "边界"] },
    { key: "comparison", label: "对比型", use: "方法 / 参数取舍类内容", beats: ["并排", "差异聚焦", "代价", "适用边界", "收束"] },
  ];
  useEffect(() => {
    let cancelled = false;
    api.listTemplates().then(({ builtin, custom }) => {
      if (!cancelled) setTemplates([...builtin, ...custom]);
    });
    return () => {
      cancelled = true;
    };
  }, []);
  // 工作区设置里的默认视频比例与默认时长预填新项目；提取与创建时仍可调整。
  // 用户改过设置（与默认值不同）才算「你填写」；没改过的仍是系统缺省值，AI 提取可以按输入推断。
  const [initial] = useState(() =>
    initialBrief(
      {
        aspectRatio: settings.aspectRatio === DEFAULT_SETTINGS.aspectRatio ? null : settings.aspectRatio,
        targetDuration: settings.targetDuration === DEFAULT_SETTINGS.targetDuration ? null : settings.targetDuration,
      },
      template?.name,
    ),
  );
  const [brief, setBrief] = useState<Brief>(initial.brief);
  const [origins, setOrigins] = useState<Origins>(initial.origins);
  // 主题类型下最近一次交给 AI 提取的那句原话：提取之后「技术主题」里是提取出的主题，建项目时仍以原话作为原始输入保存。
  const [topicSource, setTopicSource] = useState<string | null>(null);
  const [extracted, setExtracted] = useState(false);
  const [extracting, setExtracting] = useState(false);
  const [creating, setCreating] = useState(false);
  const [importing, setImporting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // 项目已建好、但随后的脚本导入失败：留在对话框里让用户重试或直接进编辑器。
  const [createdId, setCreatedId] = useState<string | null>(null);
  // 用户自己敲过项目名之后，AI 提取就不再改它。
  const nameTyped = useRef(false);
  const fileRef = useRef<HTMLInputElement>(null);
  const info = INPUT_KINDS.find((item) => item.value === kind) ?? INPUT_KINDS[0];
  const isTopic = Boolean(info.isTopic);
  // 主题类型没有内容框：提取的主题还没被改过时，再次提取仍用最初那句原话。
  const sourceText = isTopic ? (topicSource !== null && origins.topic === "inferred" ? topicSource : brief.topic.trim()) : content.trim();

  const edit = <K extends BriefField>(field: K, value: Brief[K]) => {
    const next = setBriefField(brief, origins, field, value);
    setBrief(next.brief);
    setOrigins(next.origins);
  };
  // 来源标记：用户填过的直接标「你填写」；其余要等 AI 提取过才有「AI 推断」可标，空字段不贴标签。
  const originOf = (field: BriefField): FieldOrigin | null => (origins[field] === "explicit" || extracted ? origins[field] : null);

  const switchKind = (next: InputKind) => {
    if (next === kind) return;
    // 从主题切到别的类型时，把已经写的主题带进内容框；切回主题而主题为空时反过来。
    const nextIsTopic = Boolean(INPUT_KINDS.find((item) => item.value === next)?.isTopic);
    if (nextIsTopic && !brief.topic.trim()) edit("topic", content.trim());
    if (isTopic && !content.trim()) setContent(brief.topic.trim());
    setKind(next);
  };

  const pickFile = async (file: File | undefined) => {
    if (!file) return;
    if (info.isPaper) {
      // 论文 PDF：上传给后端 Docling 解析 + 导演提取核心技术点，结果直接填充创作要求。
      setExtracting(true);
      setError(null);
      try {
        const result = await api.extractPaper(file);
        // 上传时表单里还没有可保留的显式字段：直接以提取结果为准（merge 保护逻辑照走）。
        const merged = mergeExtraction(brief, initial.origins, result.brief, result.origins);
        setBrief(merged.brief);
        setOrigins(merged.origins);
        setContent(result.excerpt);
        if (!nameTyped.current) setName(result.name);
        setExtracted(true);
      } catch (err) {
        setError(friendlyMessage(describeError(err)).message);
      } finally {
        setExtracting(false);
      }
      return;
    }
    try {
      setContent(await readFileAsText(file));
    } catch (err) {
      setError(friendlyMessage(describeError(err)).message);
    }
  };

  const extract = async () => {
    if (!sourceText) {
      setError(isTopic ? "先写下技术主题" : "先输入内容，再让 AI 提取创作要求");
      return;
    }
    setExtracting(true);
    setError(null);
    try {
      const input = extractionInput(brief, origins, kind);
      const result = await api.extractBrief({ kind, content: sourceText, explicit: input.explicit });
      const merged = mergeExtraction(brief, input.origins, result.brief, result.origins);
      // 主题类型下用户写的就是主题本身（AI 原样返回）：仍然算用户填的。
      if (isTopic && origins.topic === "explicit" && result.brief.topic.trim() === sourceText.trim()) {
        merged.origins.topic = "explicit";
      }
      setBrief(merged.brief);
      setOrigins(merged.origins);
      if (isTopic) setTopicSource(sourceText);
      if (!nameTyped.current) setName(result.name);
      setExtracted(true);
    } catch (err) {
      setError(friendlyMessage(describeError(err)).message);
    } finally {
      setExtracting(false);
    }
  };

  const openEditor = (projectId: string) => {
    close();
    router.push(`/projects/${projectId}`);
  };

  const importShots = async (projectId: string) => {
    setImporting(true);
    try {
      await api.importScript(projectId);
      openEditor(projectId);
    } catch (err) {
      // 项目已经建好：留在对话框里让人重试，或者先进编辑器（顶部有「导入分镜」）。
      setCreatedId(projectId);
      setError(`脚本导入分镜失败：${friendlyMessage(describeError(err)).message}`);
    } finally {
      setImporting(false);
    }
  };

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    const clean = sanitizeBrief(brief);
    if (!clean.topic.trim()) {
      setError("请填写技术主题");
      return;
    }
    setCreating(true);
    setError(null);
    try {
      const project = await api.createProject({
        template_key: templateKey || undefined,
        narrative_pattern: narrativePattern || undefined,
        name: name.trim() || clean.topic,
        topic: clean.topic,
        audience: clean.audience || null,
        source_kind: kind,
        source_content: isTopic ? (topicSource ?? clean.topic) : content.trim() || undefined,
        brief: clean,
        origins,
      });
      if (kind === "script" && content.trim()) {
        await importShots(project.id);
        return;
      }
      close();
      if (onCreated) onCreated(project);
      else router.push(`/projects/${project.id}`);
    } catch (err) {
      setError(friendlyMessage(describeError(err)).message);
    } finally {
      setCreating(false);
    }
  };

  return (
    <Modal title="创建新项目" close={close} size="wide">
      <form onSubmit={submit} className="space-y-4">
        {createdId ? (
          <div className="space-y-3">
            <Alert>{error}</Alert>
            <p className="text-sm leading-6 text-muted">项目已经建好。可以重试，或者先进入编辑器——顶部的「导入分镜」随时可以再导。</p>
            <div className="flex justify-end gap-2">
              <Button onClick={() => openEditor(createdId)}>进入编辑器</Button>
              <Button variant="primary" loading={importing} disabled={importing} onClick={() => void importShots(createdId)}>
                重试导入分镜
              </Button>
            </div>
          </div>
        ) : (
          <>
            <div role="tablist" aria-label="输入类型" className="flex flex-wrap gap-1 rounded-lg bg-background p-1 text-xs">
              {INPUT_KINDS.map((item) => (
                <button
                  key={item.value}
                  type="button"
                  role="tab"
                  aria-selected={kind === item.value}
                  onClick={() => switchKind(item.value)}
                  className={cn("min-h-8 rounded-md px-2 font-medium transition-colors", kind === item.value ? "bg-selected text-accent-ink" : "text-muted hover:bg-hover hover:text-ink")}
                >
                  {item.label}
                </button>
              ))}
            </div>
            <p className="text-xs leading-5 text-muted">{info.hint}。</p>

            {!isTopic ? (
              <div>
                <div className="mb-1 flex items-center justify-between gap-2 text-sm text-muted">
                  <label htmlFor="create-source">{info.label}</label>
                  {info.accepts ? (
                    <>
                      <button
                        type="button"
                        className="rounded px-2 py-1 text-xs text-accent-ink hover:bg-selected disabled:opacity-50"
                        disabled={extracting}
                        onClick={() => fileRef.current?.click()}
                      >
                        {extracting && info.isPaper ? "解析中…" : "选择文件"}
                      </button>
                      <input
                        ref={fileRef}
                        type="file"
                        accept={info.accepts}
                        className="hidden"
                        aria-label={`选择${info.label}文件`}
                        onChange={(event) => {
                          void pickFile(event.target.files?.[0]);
                          event.target.value = "";
                        }}
                      />
                    </>
                  ) : null}
                </div>
                <Textarea id="create-source" rows={7} value={content} placeholder={info.placeholder} onChange={(event) => setContent(event.target.value)} />
              </div>
            ) : null}

            <div className="flex flex-wrap items-center gap-2">
              <Button type="button" onClick={() => void extract()} loading={extracting} disabled={extracting || !sourceText}>
                <Icon name="sparkle" size={14} />
                {extracted ? "重新提取创作要求" : "AI 提取创作要求"}
              </Button>
              <span className="text-xs leading-5 text-muted">
                {extracted ? "标着「AI 推断」的是推断结果，可以直接改；改过的会记为「你填写」。" : "不提取也可以：直接在下面填写。"}
              </span>
            </div>

            {error ? <Alert>{error}</Alert> : null}

            <section aria-label="创作要求" className="space-y-3 rounded-xl border border-line bg-background p-3">
              <Field label="项目名称" hint="留空则用主题">
                <Input
                  value={name}
                  maxLength={80}
                  onChange={(event) => {
                    nameTyped.current = true;
                    setName(event.target.value);
                  }}
                />
              </Field>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <label className="block text-sm text-muted">
                  <BriefFieldLabel label={BRIEF_FIELD_LABELS.topic} origin={originOf("topic")} />
                  <Input value={brief.topic} placeholder="例如：GAE（广义优势估计）" onChange={(event) => edit("topic", event.target.value)} />
                </label>
                <label className="block text-sm text-muted">
                  <BriefFieldLabel label={BRIEF_FIELD_LABELS.audience} origin={originOf("audience")} />
                  <Input value={brief.audience} placeholder="例如：机器学习初学者" onChange={(event) => edit("audience", event.target.value)} />
                </label>
                <label className="block text-sm text-muted">
                  <BriefFieldLabel label="预计时长（秒）" origin={originOf("target_duration")} />
                  <Input
                    type="number"
                    min={MIN_TARGET_DURATION}
                    max={MAX_TARGET_DURATION}
                    value={brief.target_duration}
                    onChange={(event) => edit("target_duration", Number(event.target.value))}
                    onBlur={() => edit("target_duration", clampDuration(brief.target_duration))}
                  />
                </label>
                <label className="block text-sm text-muted">
                  <BriefFieldLabel label={BRIEF_FIELD_LABELS.tone} origin={originOf("tone")} />
                  <Select value={brief.tone} onChange={(event) => edit("tone", event.target.value)}>
                    {TONES.map((tone) => (
                      <option key={tone} value={tone}>
                        {tone}
                      </option>
                    ))}
                  </Select>
                </label>
              </div>
              <div className="text-sm text-muted">
                <BriefFieldLabel label={BRIEF_FIELD_LABELS.focus_points} origin={originOf("focus_points")} />
                <StringListEditor
                  label={BRIEF_FIELD_LABELS.focus_points}
                  items={brief.focus_points}
                  placeholder="一句话说一条要讲清的重点"
                  addLabel="添加一条重点"
                  maxItems={MAX_FOCUS_POINTS}
                  onChange={(focus_points) => edit("focus_points", focus_points)}
                />
              </div>
              {/* 内容模板（PRD §6）：决定策划 outline 的骨架；不选则由 AI 按内容自由组织。 */}
              <div className="text-sm text-muted">
                <span className="mb-1 block">内容模板（可选）</span>
                <div role="radiogroup" aria-label="内容模板" className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  {templates.map((template) => (
                    <div
                      key={template.key}
                      className={cn(
                        "relative rounded-lg border px-3 py-2 text-left transition-colors",
                        templateKey === template.key ? "border-accent bg-selected" : "border-line hover:bg-hover",
                      )}
                    >
                      <button
                        type="button"
                        role="radio"
                        aria-checked={templateKey === template.key}
                        className="w-full text-left"
                        onClick={() => setTemplateKey(templateKey === template.key ? "" : template.key)}
                      >
                        <span className="block text-sm text-ink">{template.label}</span>
                        <span className="block text-xs text-muted">{template.structure.join(" → ")}</span>
                        {template.hook ? <span className="block text-xs text-muted">Hook：{template.hook}</span> : null}
                      </button>
                      {template.custom ? (
                        <button
                          type="button"
                          aria-label={`删除模板 ${template.label}`}
                          className="absolute right-1.5 top-1.5 rounded px-1.5 text-muted hover:text-danger"
                          onClick={async () => {
                            await api.deleteTemplate(template.key);
                            setTemplates((list) => list.filter((item) => item.key !== template.key));
                            if (templateKey === template.key) setTemplateKey("");
                          }}
                        >
                          <Icon name="close" size={12} />
                        </button>
                      ) : null}
                    </div>
                  ))}
                </div>
              </div>
              {/* 叙事节拍（PRD 第三阶段）：决定「如何揭示」；策划与脚本按节拍序列组织。 */}
              <div className="text-sm text-muted">
                <span className="mb-1 block">叙事节拍（可选）</span>
                <div role="radiogroup" aria-label="叙事节拍" className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                  {NARRATIVE_PATTERNS.map((pattern) => (
                    <button
                      key={pattern.key}
                      type="button"
                      role="radio"
                      aria-checked={narrativePattern === pattern.key}
                      className={cn(
                        "rounded-lg border px-3 py-2 text-left transition-colors",
                        narrativePattern === pattern.key ? "border-accent bg-selected" : "border-line hover:bg-hover",
                      )}
                      onClick={() => setNarrativePattern(narrativePattern === pattern.key ? "" : pattern.key)}
                    >
                      <span className="block text-sm text-ink">{pattern.label}</span>
                      <span className="block text-xs text-muted">{pattern.use}</span>
                      <span className="block text-xs text-muted">{pattern.beats.join(" → ")}</span>
                    </button>
                  ))}
                </div>
              </div>
              <div className="text-sm text-muted">
                <BriefFieldLabel label={BRIEF_FIELD_LABELS.aspect_ratio} origin={originOf("aspect_ratio")} />
                {/* 输出比例决定全片画布（安全区、分区与布局都按画幅排）：生成分镜场景之后不能再改，所以在建项目时选。 */}
                <div role="radiogroup" aria-label={BRIEF_FIELD_LABELS.aspect_ratio} className="mt-1 grid grid-cols-1 gap-2 sm:grid-cols-2">
                  {SUPPORTED_RATIOS.map((ratio) => (
                    <button
                      key={ratio.value}
                      type="button"
                      role="radio"
                      aria-checked={brief.aspect_ratio === ratio.value}
                      onClick={() => edit("aspect_ratio", ratio.value)}
                      className={cn(
                        "rounded-lg border px-3 py-2 text-left transition-colors",
                        brief.aspect_ratio === ratio.value ? "border-accent bg-selected" : "border-line hover:bg-hover",
                      )}
                    >
                      <span className="block text-sm text-ink">{ratio.label}</span>
                      <span className="block text-xs text-muted">{ratio.size}</span>
                      <span className="block text-xs text-muted">适合 {ratio.platforms}</span>
                    </button>
                  ))}
                </div>
              </div>
            </section>

            <Button variant="primary" type="submit" className="w-full" loading={creating || importing} disabled={creating || importing || !brief.topic.trim()}>
              {kind === "script" && content.trim() ? "创建并导入分镜" : "创建并进入编辑器"}
            </Button>
          </>
        )}
      </form>
    </Modal>
  );
}

export function RenameProjectDialog({ project, close, onRenamed }: { project: Project; close: () => void; onRenamed: () => void }) {
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [name, setName] = useState(project.name);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    const next = name.trim();
    if (!next) return;
    setSaving(true);
    setError(null);
    try {
      await api.updateProject(project.id, { name: next });
      close();
      onRenamed();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
      setSaving(false);
    }
  };

  return (
    <Modal title="重命名项目" close={close}>
      <form onSubmit={submit}>
        {error ? <div className="mb-3">
          <Alert>{error}</Alert>
        </div> : null}
        <Field label="项目名称">
          <Input value={name} onChange={(e) => setName(e.target.value)} required autoFocus maxLength={80} aria-invalid={!name.trim() || undefined} />
        </Field>
        {!name.trim() ? (
          <p className="mt-2 text-xs text-warning" role="alert">
            名称不能为空：填一个名字才能保存。
          </p>
        ) : null}
        <Button variant="primary" type="submit" className="mt-4" loading={saving} disabled={!name.trim()}>
          保存名称
        </Button>
      </form>
    </Modal>
  );
}

export function DeleteProjectDialog({ project, close, onDeleted }: { project: Project; close: () => void; onDeleted: () => void }) {
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const confirm = async () => {
    setDeleting(true);
    setError(null);
    try {
      await api.deleteProject(project.id);
      close();
      onDeleted();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
      setDeleting(false);
    }
  };

  return (
    <Modal title="删除项目？" close={close}>
      <p className="text-sm leading-6 text-muted">「{project.name}」的分镜、配音与成片都将被删除，无法撤消。</p>
      {error ? (
        <div className="mt-3">
          <Alert>{error}</Alert>
        </div>
      ) : null}
      <div className="mt-4 flex justify-end gap-2">
        <Button variant="secondary" onClick={close}>
          取消
        </Button>
        <Button variant="danger" onClick={confirm} loading={deleting}>
          删除项目
        </Button>
      </div>
    </Modal>
  );
}
