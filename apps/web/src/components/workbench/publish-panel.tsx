"use client";

import { useState } from "react";
import { api, describeError, mediaUrl, type PublishSpecResult } from "@/lib/api";
import type { Project } from "@/lib/types";
import { Alert, Button, Field, Input, Select, Textarea } from "../ui";

/**
 * 发布辅助（PRD §5.8.5）：从成片任意一帧做封面（可叠加标题）、AI 生成发布文案
 * （可编辑、一键复制、极限词提醒）与目标平台发布规格检查。系统不执行自动发布。
 */
export function PublishPanel({
  project,
  onProject,
  onError,
  coverLocked = false,
}: {
  project: Project;
  /** 封面 / 文案保存成功后把服务端返回的项目合回宿主状态（避免整页刷新把页签重置掉）。 */
  onProject: (project: Project) => void;
  onError: (message: string) => void;
  /** AI 任务进行中（owner 决策⑤）：从成片生成封面禁用；发布文案生成按设计继续放开。 */
  coverLocked?: boolean;
}) {
  const [coverTime, setCoverTime] = useState("0");
  const [coverTitle, setCoverTitle] = useState("");
  const [busyCover, setBusyCover] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [platform, setPlatform] = useState("douyin");
  const [spec, setSpec] = useState<PublishSpecResult | null>(null);
  const [checking, setChecking] = useState(false);

  const copy = project.publish_copy;
  const [title, setTitle] = useState(copy?.title ?? "");
  const [description, setDescription] = useState(copy?.description ?? "");
  const [hashtags, setHashtags] = useState((copy?.hashtags ?? []).join("，"));
  const [prevCopy, setPrevCopy] = useState(copy);
  if (prevCopy !== copy) {
    setPrevCopy(copy);
    setTitle(copy?.title ?? "");
    setDescription(copy?.description ?? "");
    setHashtags((copy?.hashtags ?? []).join("，"));
  }
  const [savedCopy, setSavedCopy] = useState(false);

  const tags = hashtags
    .split(/[,，]/)
    .map((tag) => tag.trim())
    .filter(Boolean);
  const warnings = copy?.warnings ?? [];

  const generateCopy = async () => {
    setGenerating(true);
    try {
      const saved = await api.generatePublishCopy(project.id);
      setPrevCopy(saved.publish_copy);
      setTitle(saved.publish_copy?.title ?? "");
      setDescription(saved.publish_copy?.description ?? "");
      setHashtags((saved.publish_copy?.hashtags ?? []).join("，"));
      setSavedCopy(false);
    } catch (error) {
      onError(describeError(error));
    } finally {
      setGenerating(false);
    }
  };

  const saveCopy = async () => {
    try {
      const saved = await api.updateProject(project.id, {
        publish_copy: { title: title.trim() || "未命名", description: description.trim(), hashtags: tags },
      });
      setPrevCopy(saved.publish_copy);
      setSavedCopy(true);
    } catch (error) {
      onError(describeError(error));
    }
  };

  const setCover = async () => {
    setBusyCover(true);
    try {
      const saved = await api.setCover(project.id, { time: Number(coverTime) || 0, title: coverTitle.trim() || undefined });
      setPrevCopy(saved.publish_copy);
      // 原位合入新封面（cover_url 指向服务端新生成的文件，重新生成不会命中旧图缓存）；整页刷新会把左栏页签重置回「分镜」。
      onProject(saved);
    } catch (error) {
      onError(describeError(error));
    } finally {
      setBusyCover(false);
    }
  };

  const checkSpec = async () => {
    setChecking(true);
    try {
      setSpec(await api.publishSpec(project.id, platform));
    } catch (error) {
      onError(describeError(error));
    } finally {
      setChecking(false);
    }
  };

  const copyAll = async () => {
    const text = [title.trim(), description.trim(), tags.map((tag) => `#${tag}`).join(" ")].filter(Boolean).join("\n\n");
    await navigator.clipboard.writeText(text);
    setSavedCopy(true);
  };

  return (
    <div className="space-y-3 overflow-y-auto p-3 text-sm">
      <section aria-label="封面" className="space-y-2 rounded-xl border border-line bg-panel p-3">
        <div className="font-medium text-ink">封面</div>
        {project.cover_url ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={mediaUrl(project.cover_url)} alt="项目封面" className="h-40 rounded-lg border border-line object-cover" />
        ) : (
          <p className="text-xs text-muted">还没有封面。导出成功后会自动取首帧；也可以从成片任意一帧生成。</p>
        )}
        <div className="grid grid-cols-2 gap-2">
          <Field label="取帧时间（秒）" hint="从最后一次导出的成片里取这一帧">
            <Input type="number" min={0} step={0.5} value={coverTime} onChange={(e) => setCoverTime(e.target.value)} />
          </Field>
          <Field label="封面标题（可选）" hint="叠加在封面底部；需要中文字体">
            <Input value={coverTitle} placeholder="留空不加标题" onChange={(e) => setCoverTitle(e.target.value)} />
          </Field>
        </div>
        <Button size="sm" onClick={setCover} loading={busyCover} disabled={coverLocked || project.status !== "exported"} title={coverLocked ? "任务生成中，封面暂不可生成" : undefined}>
          从成片生成封面
        </Button>
      </section>

      <section aria-label="发布文案" className="space-y-2 rounded-xl border border-line bg-panel p-3">
        <div className="flex items-center justify-between">
          <div className="font-medium text-ink">发布文案</div>
          <Button size="sm" onClick={generateCopy} loading={generating} disabled={project.status !== "exported"}>
            {copy ? "重新生成" : "AI 生成文案"}
          </Button>
        </div>
        {project.status !== "exported" ? <p className="text-xs text-muted">导出成片之后才能生成发布文案。</p> : null}
        {warnings.length > 0 ? (
          <Alert>
            文案里出现极限词（{warnings.join("、")}），平台可能判定违规，请自行修改。
          </Alert>
        ) : null}
        {copy || title ? (
          <div className="space-y-2">
            <Field label="标题">
              <Input value={title} onChange={(e) => setTitle(e.target.value)} />
            </Field>
            <Field label="正文">
              <Textarea rows={4} value={description} onChange={(e) => setDescription(e.target.value)} />
            </Field>
            <Field label="话题标签" hint="逗号分隔；发布时会补 # 号">
              <Input value={hashtags} onChange={(e) => setHashtags(e.target.value)} />
            </Field>
            <div className="flex items-center gap-2">
              <Button size="sm" variant="primary" onClick={saveCopy}>
                保存文案
              </Button>
              <Button size="sm" onClick={() => void copyAll()}>
                一键复制
              </Button>
              {savedCopy ? <span className="text-xs text-success">已保存</span> : null}
            </div>
          </div>
        ) : null}
      </section>

      <section aria-label="发布规格" className="space-y-2 rounded-xl border border-line bg-panel p-3">
        <div className="font-medium text-ink">发布规格检查</div>
        <div className="flex items-center gap-2">
          <Select value={platform} onChange={(e) => setPlatform(e.target.value)} wrapperClassName="flex-1">
            <option value="douyin">抖音（9:16）</option>
            <option value="bilibili">哔哩哔哩（16:9）</option>
            <option value="wechat-channels">微信视频号（9:16）</option>
            <option value="auto">按比例推荐</option>
          </Select>
          <Button size="sm" onClick={checkSpec} loading={checking} disabled={project.status !== "exported"}>
            检查
          </Button>
        </div>
        {spec ? (
          <div className="space-y-1 text-xs">
            <div className="text-muted">
              成片 {spec.duration.toFixed(1)} 秒 · {spec.width}×{spec.height}
              {spec.bitrateMbps != null ? ` · 约 ${spec.bitrateMbps} Mbps` : ""}
            </div>
            {spec.problems.length === 0 ? (
              <p className="text-success">符合{spec.label}的发布规格。</p>
            ) : (
              <ul className="list-disc space-y-0.5 pl-4 text-warning">
                {spec.problems.map((problem, index) => (
                  <li key={index}>{problem.message}</li>
                ))}
              </ul>
            )}
          </div>
        ) : null}
      </section>
    </div>
  );
}
