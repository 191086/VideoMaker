"use client";

/* eslint-disable @next/next/no-img-element -- 素材缩略图来自媒体端点（运行时才知道地址），只要按需懒加载，不走 Next 的图片优化 */

import { useRef, useState, type DragEvent } from "react";
import { Icon } from "@/components/icon";
import { Modal } from "@/components/modal";
import { Button, ProgressBar } from "@/components/ui";
import { ASSET_ACCEPT, describeAsset, uploadProblem } from "@/lib/assets";
import { api } from "@/lib/api";
import type { Asset, AssetKind } from "@/lib/types";
import { cn } from "@/lib/utils";

const KIND_LABELS: Record<AssetKind, string> = { image: "图片", video: "视频", audio: "音频" };
const FILTERS = ["all", "image", "video", "audio"] as const;
type Filter = (typeof FILTERS)[number];

/** 首次上传前确认过「拥有素材使用权」后记住，之后不再打断。 */
const CONSENT_KEY = "videomaker.assetConsent";

const smallAction =
  "rounded px-1.5 py-1 text-[11px] font-medium text-muted hover:bg-hover hover:text-ink disabled:opacity-40";

function hasConsent(): boolean {
  try {
    return window.localStorage.getItem(CONSENT_KEY) === "1";
  } catch {
    return false;
  }
}

export interface AssetUpload {
  name: string;
  /** 0~1。 */
  progress: number;
}

interface AssetsPanelProps {
  assets: Asset[];
  loading: boolean;
  uploads: AssetUpload[];
  /** 项目当前封面的相对地址：对应的素材卡片上标出「封面」。 */
  coverUrl: string | null;
  onUpload: (files: File[]) => void;
  onInsert: (asset: Asset) => void;
  onSetCover: (asset: Asset) => void;
  /** 音频素材设为背景音乐：打开配乐弹窗并预选这个素材。 */
  onSetMusic: (asset: Asset) => void;
  onDelete: (asset: Asset) => void;
  /** 上传过程中服务端拒绝或网络失败的原因（宿主给出）。 */
  uploadError: string | null;
  /** 同步长操作（如导出检查）进行中：上传入口暂用。AI 任务进行中上传是放开的（设计 §7）。 */
  uploadDisabled?: boolean;
  /** AI 任务进行中：插入 / 设封面 / 设为背景音乐 / 删除这些会碰项目数据的动作停用；上传不受影响。 */
  editDisabled?: boolean;
}

/**
 * 工作台左栏的素材面板（PRD §5 素材库）：拖拽或选择文件上传、按类型筛选、插入画布 / 设为封面 / 设为背景音乐 / 删除。
 * 上传、插入、删除的实际动作由宿主执行（要写进操作历史、刷新项目封面）；这里只管选择与展示。
 */
export function AssetsPanel({
  assets,
  loading,
  uploads,
  coverUrl,
  onUpload,
  onInsert,
  onSetCover,
  onSetMusic,
  onDelete,
  uploadError,
  uploadDisabled = false,
  editDisabled = false,
}: AssetsPanelProps) {
  const [filter, setFilter] = useState<Filter>("all");
  const [dragging, setDragging] = useState(false);
  // 选好了文件、但还没确认过素材权利：确认后再交给宿主上传。
  const [awaitingConsent, setAwaitingConsent] = useState<File[] | null>(null);
  // 上传前就发现的问题（格式、大小）：按「文件名：原因」列出，合规的文件照常上传。
  const [rejected, setRejected] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const take = (list: FileList | File[]) => {
    const files = [...list];
    if (files.length === 0) return;
    const problems: string[] = [];
    const ok = files.filter((file) => {
      const problem = uploadProblem(file);
      if (problem) problems.push(`${file.name}：${problem}`);
      return problem === null;
    });
    setRejected(problems.length > 0 ? problems.join("；") : null);
    if (ok.length === 0) return;
    if (hasConsent()) onUpload(ok);
    else setAwaitingConsent(ok);
  };

  const consented = () => {
    try {
      window.localStorage.setItem(CONSENT_KEY, "1");
    } catch {
      // 隐私模式下写不进去：下次上传再问一遍
    }
    if (awaitingConsent) onUpload(awaitingConsent);
    setAwaitingConsent(null);
  };

  const dragDepth = useRef(0);
  const onDragEnter = (event: DragEvent) => {
    event.preventDefault();
    dragDepth.current += 1;
    setDragging(true);
  };
  const onDragLeave = (event: DragEvent) => {
    event.preventDefault();
    dragDepth.current = Math.max(0, dragDepth.current - 1);
    if (dragDepth.current === 0) setDragging(false);
  };
  const onDrop = (event: DragEvent) => {
    event.preventDefault();
    dragDepth.current = 0;
    setDragging(false);
    if (!uploadDisabled) take(event.dataTransfer.files);
  };

  const visible = filter === "all" ? assets : assets.filter((asset) => asset.kind === filter);
  const counts = Object.fromEntries(FILTERS.map((kind) => [kind, kind === "all" ? assets.length : assets.filter((a) => a.kind === kind).length])) as Record<Filter, number>;

  return (
    <div className="flex h-full flex-col rounded-xl border border-line bg-panel p-3">
      <div className="mb-2 flex items-center justify-between px-1">
        <span className="text-base font-bold">
          素材 <span className="text-muted">{assets.length}</span>
        </span>
        <button type="button" className={cn("rounded-lg px-2 py-1.5 text-xs font-medium text-accent-ink hover:bg-selected", uploadDisabled && "opacity-40")} onClick={() => inputRef.current?.click()} disabled={uploadDisabled}>
          <Icon name="upload" size={14} className="mr-1 inline" />
          上传
        </button>
        <input
          ref={inputRef}
          type="file"
          multiple
          accept={ASSET_ACCEPT}
          className="hidden"
          aria-label="选择要上传的素材文件"
          onChange={(event) => {
            if (event.target.files) take(event.target.files);
            // 清空以便同一文件可以再次选择。
            event.target.value = "";
          }}
        />
      </div>

      <div className="min-h-0 flex-1 space-y-2 overflow-y-auto pr-1">
        <button
          type="button"
          onClick={() => inputRef.current?.click()}
          disabled={uploadDisabled}
          onDragEnter={onDragEnter}
          onDragOver={(event) => event.preventDefault()}
          onDragLeave={onDragLeave}
          onDrop={onDrop}
          className={cn(
            "flex w-full flex-col items-center justify-center gap-1 rounded-lg border border-dashed px-3 py-4 text-xs text-muted transition-colors",
            dragging ? "border-accent bg-selected text-accent-ink" : "border-line hover:border-accent/50 hover:text-ink",
          )}
        >
          <Icon name="image" size={20} />
          <span>拖拽文件到这里，或点击选择</span>
          <span className="text-[11px] text-muted/70">图片 ≤ 15 MB · 视频 ≤ 200 MB · 音频 ≤ 30 MB</span>
        </button>

        {uploadError ? (
          <p className="rounded-lg border border-danger/40 bg-danger/10 px-2 py-1.5 text-xs leading-relaxed text-danger" role="alert">
            上传失败：{uploadError}
          </p>
        ) : null}
        {rejected ? (
          <p className="rounded-lg border border-warning/40 bg-warning-panel px-2 py-1.5 text-xs leading-relaxed text-warning" role="alert">
            有文件没有上传：{rejected}
          </p>
        ) : null}

        {uploads.length > 0 ? (
          <ul className="space-y-1.5 rounded-lg border border-line bg-background p-2" aria-label="正在上传">
            {uploads.map((item) => (
              <li key={item.name} className="text-xs">
                <div className="flex items-center justify-between gap-2 text-muted">
                  <span className="truncate">{item.name}</span>
                  <span className="shrink-0 font-mono">{Math.round(item.progress * 100)}%</span>
                </div>
                <ProgressBar value={item.progress} className="mt-1 h-1" />
              </li>
            ))}
          </ul>
        ) : null}

        <div className="flex gap-1" role="tablist" aria-label="素材类型">
          {FILTERS.map((kind) => (
            <button
              key={kind}
              type="button"
              role="tab"
              aria-selected={filter === kind}
              onClick={() => setFilter(kind)}
              className={cn("min-h-8 flex-1 rounded-md px-1 text-xs transition-colors", filter === kind ? "bg-selected font-medium text-accent-ink" : "text-muted hover:bg-hover hover:text-ink")}
            >
              {kind === "all" ? "全部" : KIND_LABELS[kind]}
              <span className="ml-1 font-mono text-[11px] text-muted">{counts[kind]}</span>
            </button>
          ))}
        </div>

        {loading ? (
          <p className="px-1 text-xs text-muted">加载中…</p>
        ) : visible.length === 0 ? (
          <p className="px-1 py-6 text-center text-xs leading-relaxed text-muted">
            {assets.length === 0 ? "还没有素材。上传图片或视频后，可以一键插入到当前分镜的画布。" : `还没有${KIND_LABELS[filter as AssetKind]}素材。`}
          </p>
        ) : (
          <ul className="grid grid-cols-2 gap-2">
            {visible.map((asset) => {
              const insertable = asset.kind !== "audio";
              const isCover = coverUrl !== null && asset.thumb_url === coverUrl;
              return (
                <li key={asset.id} className="group overflow-hidden rounded-lg border border-line bg-background">
                  <button
                    type="button"
                    onClick={() => insertable && onInsert(asset)}
                    disabled={editDisabled || !insertable}
                    title={insertable ? "插入到当前分镜的画布" : "音频素材用于背景音乐"}
                    aria-label={insertable ? `插入素材 ${asset.name}` : `素材 ${asset.name}`}
                    className="relative block aspect-[4/3] w-full bg-sidebar"
                  >
                    {asset.thumb_url ? (
                      // 缩略图经媒体端点取；对象不可变，不需要防缓存时间戳。
                      <img src={api.mediaUrl(asset.thumb_url)} alt="" loading="lazy" className="h-full w-full object-cover" />
                    ) : (
                      <span className="grid h-full w-full place-items-center text-muted">
                        <Icon name="music" size={22} />
                      </span>
                    )}
                    {asset.kind === "video" ? (
                      <span className="absolute right-1.5 top-1.5 rounded bg-black/70 px-1 text-[10px] text-white">
                        <Icon name="film" size={11} className="mr-0.5 inline" />
                        视频
                      </span>
                    ) : null}
                    {isCover ? (
                      <span className="absolute left-1.5 top-1.5 rounded bg-accent px-1 text-[10px] font-medium text-black">封面</span>
                    ) : null}
                  </button>
                  <div className="p-1.5">
                    <div className="truncate text-xs text-ink" title={asset.name}>
                      {asset.name}
                    </div>
                    <div className="mt-0.5 truncate font-mono text-[11px] text-muted">{describeAsset(asset)}</div>
                    <div className="mt-1 flex flex-wrap gap-0.5 opacity-0 transition-opacity focus-within:opacity-100 group-hover:opacity-100">
                      {insertable ? (
                        <button type="button" className={smallAction} disabled={editDisabled} onClick={() => onInsert(asset)}>
                          插入画布
                        </button>
                      ) : (
                        <button
                          type="button"
                          className={cn(smallAction, "text-accent-ink hover:bg-selected hover:text-accent-ink")}
                          disabled={editDisabled}
                          onClick={() => onSetMusic(asset)}
                          title="打开背景音乐设置并预选这条音频"
                        >
                          设为背景音乐
                        </button>
                      )}
                      {asset.kind === "image" && !isCover ? (
                        <button type="button" className={smallAction} disabled={editDisabled} onClick={() => onSetCover(asset)}>
                          设为封面
                        </button>
                      ) : null}
                      <button
                        type="button"
                        className={cn(smallAction, "ml-auto text-danger hover:bg-danger/10 hover:text-danger")}
                        disabled={editDisabled}
                        onClick={() => onDelete(asset)}
                        aria-label={`删除素材 ${asset.name}`}
                      >
                        <Icon name="trash" size={12} className="inline" />
                      </button>
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>
        )}

        <p className="px-1 text-[11px] leading-relaxed text-muted/70">
          上传即表示你确认拥有这些素材的使用权；成片里的图片、视频与音乐由你负责权利。
        </p>
      </div>

      {awaitingConsent ? (
        <Modal title="上传前请确认" close={() => setAwaitingConsent(null)}>
          <div className="space-y-3 text-sm leading-relaxed text-ink/90">
            <p>
              即将上传 {awaitingConsent.length} 个文件。请确认你对这些素材（图片、视频、音频）拥有使用权，或已获得权利人的授权；
              素材会出现在导出的视频里，相关的版权与合规责任由你承担。
            </p>
            <div className="flex justify-end gap-2">
              <Button variant="ghost" onClick={() => setAwaitingConsent(null)}>
                取消
              </Button>
              <Button onClick={consented}>我确认拥有使用权</Button>
            </div>
          </div>
        </Modal>
      ) : null}
    </div>
  );
}

interface AssetPickerProps {
  assets: Asset[];
  /** 只要这一类：给 image 元素选图片，给 video 元素选视频。 */
  kind: AssetKind;
  onPick: (asset: Asset) => void;
  close: () => void;
}

/** 从素材库里挑一个，用作某个 image / video 元素的来源。 */
export function AssetPicker({ assets, kind, onPick, close }: AssetPickerProps) {
  const options = assets.filter((asset) => asset.kind === kind);
  return (
    <Modal title={kind === "image" ? "选择图片素材" : "选择视频素材"} close={close}>
      {options.length === 0 ? (
        <p className="text-sm leading-relaxed text-muted">
          素材库里还没有{KIND_LABELS[kind]}。在左侧「素材」里上传后即可在这里选择。
        </p>
      ) : (
        <ul className="grid max-h-[60dvh] grid-cols-3 gap-2 overflow-y-auto">
          {options.map((asset) => (
            <li key={asset.id}>
              <button
                type="button"
                onClick={() => {
                  onPick(asset);
                  close();
                }}
                className="w-full overflow-hidden rounded-lg border border-line bg-background text-left hover:border-accent/60"
              >
                <span className="block aspect-[4/3] bg-sidebar">
                  {asset.thumb_url ? <img src={api.mediaUrl(asset.thumb_url)} alt="" className="h-full w-full object-cover" /> : null}
                </span>
                <span className="block truncate px-1.5 py-1 text-xs text-ink" title={asset.name}>
                  {asset.name}
                </span>
                <span className="block truncate px-1.5 pb-1 font-mono text-[11px] text-muted">{describeAsset(asset)}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </Modal>
  );
}
