"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { Project } from "@/lib/types";
import type { Template } from "./templates";
import { Modal } from "./modal";
import { Alert, Button, Field, Input } from "./ui";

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
  const [error, setError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [form, setForm] = useState({
    name: template?.name ?? "",
    topic: template?.name ?? "",
    audience: "",
  });

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!form.topic.trim()) return;
    setCreating(true);
    setError(null);
    try {
      const project = await api.createProject({
        name: form.name.trim() || form.topic.trim(),
        topic: form.topic.trim(),
        audience: form.audience.trim() || null,
      });
      close();
      if (onCreated) onCreated(project);
      else router.push(`/projects/${project.id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
      setCreating(false);
    }
  };

  return (
    <Modal title="创建新项目" close={close}>
      <form onSubmit={submit} className="space-y-4">
        <p className="text-sm leading-6 text-muted">
          输入技术主题，AI 导演将生成策划、脚本与分镜；也可以参考动画模板快速开始。
        </p>
        {error ? <Alert>{error}</Alert> : null}
        <Field label="项目名称" hint="留空则使用主题">
          <Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="例如：一分钟理解梯度下降" maxLength={80} />
        </Field>
        <Field label="技术主题">
          <Input value={form.topic} onChange={(e) => setForm({ ...form, topic: e.target.value })} placeholder="梯度下降" required maxLength={120} />
        </Field>
        <Field label="目标受众" hint="可选">
          <Input value={form.audience} onChange={(e) => setForm({ ...form, audience: e.target.value })} placeholder="算法初学者" />
        </Field>
        <Button variant="primary" type="submit" className="w-full" loading={creating} disabled={!form.topic.trim()}>
          创建并进入编辑器
        </Button>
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
          <Input value={name} onChange={(e) => setName(e.target.value)} required autoFocus maxLength={80} />
        </Field>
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
