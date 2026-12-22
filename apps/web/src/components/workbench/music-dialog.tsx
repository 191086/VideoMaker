"use client";

import { useRef, useState } from "react";
import { api, describeError } from "@/lib/api";
import type { Asset, Project } from "@/lib/types";
import { Alert, Button, Field, Input, Select, Switch } from "../ui";
import { Modal } from "../modal";

/**
 * 背景音乐设置（PRD §5.7.3）：选一条项目里已上传的音频素材，设音量、淡入淡出与裁剪。
 * 成片在导出拼接后的混音步里合成；预览立即按同一组参数叠加播放。
 */
export function MusicDialog({
  project,
  assets,
  busy,
  initialKey,
  close,
  onSaved,
  onSaveError,
}: {
  project: Project;
  /** 项目素材（工作台已加载）；音频素材从这里面挑。 */
  assets: Asset[] | null;
  busy: boolean;
  /** 打开时预选的音频素材 src（素材页签「设为背景音乐」带进来）；不传就用项目当前的。 */
  initialKey?: string | null;
  close: () => void;
  onSaved: (project: Project) => void;
  onSaveError: (error: unknown) => void;
}) {
  const current = project.music;
  const [key, setKey] = useState(initialKey ?? current?.key ?? "");
  const [volume, setVolume] = useState(String(current?.volume ?? 0.5));
  const [fadeIn, setFadeIn] = useState(String(current?.fadeIn ?? 0));
  const [fadeOut, setFadeOut] = useState(String(current?.fadeOut ?? 0));
  const [trimStart, setTrimStart] = useState(String(current?.trimStart ?? 0));
  const [trimEnd, setTrimEnd] = useState(current?.trimEnd != null ? String(current.trimEnd) : "");
  const [loop, setLoop] = useState(current?.loop ?? true);
  const audioAssets = (assets ?? []).filter((asset) => asset.kind === "audio");
  const changed = useRef(false);

  const numberOr = (text: string, fallback: number) => {
    const value = Number(text);
    return Number.isFinite(value) ? value : fallback;
  };

  const save = async () => {
    changed.current = false;
    try {
      const saved = await api.updateProject(project.id, {
        music: {
          key,
          volume: Math.max(0, Math.min(1, numberOr(volume, 0.5))),
          fadeIn: Math.max(0, Math.min(10, numberOr(fadeIn, 0))),
          fadeOut: Math.max(0, Math.min(10, numberOr(fadeOut, 0))),
          trimStart: Math.max(0, numberOr(trimStart, 0)),
          ...(trimEnd.trim() === "" ? {} : { trimEnd: Math.max(0, numberOr(trimEnd, 0)) }),
          loop,
        },
      });
      changed.current = true;
      onSaved(saved);
      close();
    } catch (error) {
      onSaveError(describeError(error));
    }
  };

  const clear = async () => {
    try {
      const saved = await api.updateProject(project.id, { music: null });
      onSaved(saved);
      close();
    } catch (error) {
      onSaveError(describeError(error));
    }
  };

  return (
    <Modal title="背景音乐" close={close}>
      <div className="space-y-3 text-sm">
        {!audioAssets || audioAssets.length === 0 ? (
          <Alert>这个项目还没有音频素材：先到工作台的「素材」页签上传一个 mp3 / wav / m4a / ogg 文件，再来设置背景音乐。</Alert>
        ) : null}
        {audioAssets.length > 0 ? (
          <Field label="音频素材" hint="只列出这个项目上传过的音频；更换不会影响已生成的分镜">
            <Select value={key} onChange={(e) => setKey(e.target.value)}>
              <option value="">选择音频…</option>
              {audioAssets.map((asset) => (
                <option key={asset.id} value={asset.src}>
                  {asset.name}（{asset.duration?.toFixed(1) ?? "?"}s）
                </option>
              ))}
            </Select>
          </Field>
        ) : null}
        <div className="grid grid-cols-2 gap-3">
          <Field label="音量（0 ~ 1）" hint="配音不会被压低；0.3 左右合适">
            <Input type="number" min={0} max={1} step={0.05} value={volume} onChange={(e) => setVolume(e.target.value)} />
          </Field>
          <div className="flex min-h-11 items-center">
            <Switch checked={loop} onCheckedChange={setLoop} label={loop ? "循环铺满全片" : "播完一遍即止"} className="w-full" />
          </div>
          <Field label="淡入（秒）">
            <Input type="number" min={0} max={10} step={0.5} value={fadeIn} onChange={(e) => setFadeIn(e.target.value)} />
          </Field>
          <Field label="淡出（秒）">
            <Input type="number" min={0} max={10} step={0.5} value={fadeOut} onChange={(e) => setFadeOut(e.target.value)} />
          </Field>
          <Field label="从第几秒开始" hint="裁掉开头（如前奏）">
            <Input type="number" min={0} step={0.5} value={trimStart} onChange={(e) => setTrimStart(e.target.value)} />
          </Field>
          <Field label="到第几秒结束" hint="留空裁到素材末尾；循环段是这个区间">
            <Input type="number" min={0} step={0.5} value={trimEnd} onChange={(e) => setTrimEnd(e.target.value)} />
          </Field>
        </div>
        <div className="flex items-center justify-between gap-2">
          <span className="text-xs text-muted">导出时混入成片：配音不会被压低。预览会按同一组参数播放。</span>
          <div className="flex items-center gap-2">
            {current ? (
              <Button onClick={clear} disabled={busy}>
                移除背景音乐
              </Button>
            ) : null}
            <Button variant="primary" loading={busy} disabled={busy || !key} onClick={() => void save()}>
              保存
            </Button>
          </div>
        </div>
      </div>
    </Modal>
  );
}
