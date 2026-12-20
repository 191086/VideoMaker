/**
 * 素材库的纯逻辑（不依赖 React / DOM 文件选择器，也不依赖 workspace 包，便于 node:test 直接跑）：
 * 上传前的格式与大小判断、展示文案、插入画布时的元素几何。
 * 后端的校验（app/core/assets.py）是最终裁决，这里先在浏览器里拦下明显不合规的文件，省一次上传。
 */

import type { Asset, AssetKind } from "./types";

/** 与后端 ASSET_KINDS 一致：小写后缀（不含点）与大小上限（MB）。 */
export const ASSET_RULES: Record<AssetKind, { label: string; suffixes: string[]; maxMb: number }> = {
  image: { label: "图片", suffixes: ["png", "jpg", "jpeg", "webp", "gif"], maxMb: 15 },
  video: { label: "视频", suffixes: ["mp4", "webm", "mov"], maxMb: 200 },
  audio: { label: "音频", suffixes: ["mp3", "wav", "m4a", "ogg"], maxMb: 30 },
};

const MiB = 1024 * 1024;

export interface PickedFile {
  name: string;
  size: number;
}

/** 按后缀判断素材种类；不支持的后缀返回 null。 */
export function assetKindOf(file: PickedFile): AssetKind | null {
  const dot = file.name.lastIndexOf(".");
  const suffix = dot < 0 ? "" : file.name.slice(dot + 1).toLowerCase();
  return (Object.keys(ASSET_RULES) as AssetKind[]).find((kind) => ASSET_RULES[kind].suffixes.includes(suffix)) ?? null;
}

/** 上传前能发现的问题：不支持的格式、超过大小上限、空文件。返回给用户看的原因，合规返回 null。 */
export function uploadProblem(file: PickedFile): string | null {
  const kind = assetKindOf(file);
  if (!kind) {
    const supported = (Object.keys(ASSET_RULES) as AssetKind[])
      .map((name) => `${ASSET_RULES[name].label} .${ASSET_RULES[name].suffixes.join(" .")}`)
      .join("，");
    return `不支持的格式。仅支持 ${supported}`;
  }
  if (file.size === 0) return "文件是空的";
  if (file.size > ASSET_RULES[kind].maxMb * MiB) {
    return `超过${ASSET_RULES[kind].label}的大小上限 ${ASSET_RULES[kind].maxMb} MB`;
  }
  return null;
}

/** 文件选择框的 accept 属性。 */
export const ASSET_ACCEPT = (Object.keys(ASSET_RULES) as AssetKind[])
  .flatMap((kind) => ASSET_RULES[kind].suffixes)
  .map((suffix) => `.${suffix}`)
  .join(",");

export function formatBytes(size: number): string {
  if (size < 1024) return `${size} B`;
  if (size < MiB) return `${Math.round(size / 1024)} KB`;
  return `${(size / MiB).toFixed(size < 10 * MiB ? 1 : 0)} MB`;
}

function formatDuration(seconds: number): string {
  const total = Math.max(0, Math.round(seconds));
  return `${String(Math.floor(total / 60)).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`;
}

/** 素材卡片上的一行说明：图片给尺寸，音视频给时长，最后都带文件大小。 */
export function describeAsset(asset: Pick<Asset, "kind" | "width" | "height" | "duration" | "size">): string {
  const parts: string[] = [];
  if (asset.width && asset.height) parts.push(`${asset.width}×${asset.height}`);
  // 0 或负数意味着没有时长（图片，或探测失败）。
  if (asset.duration !== null && asset.duration !== undefined && asset.duration > 0) parts.push(formatDuration(asset.duration));
  parts.push(formatBytes(asset.size));
  return parts.join(" · ");
}

// ---------------------------------------------------------------------------
// 插入画布
// ---------------------------------------------------------------------------

/** 插入画布的素材元素（DSL 的 image / video）；其余默认值由 parseScene 补齐。 */
export interface AssetElement {
  id: string;
  type: "image" | "video";
  props: {
    x: number;
    y: number;
    width: number;
    height: number;
    src: string;
    fit: "contain";
    /** 图片的宽高比（宽 / 高）：元素盒取整后与图片比例有出入，带上它图上标注才能对准画面。 */
    aspectRatio?: number;
  };
}

/** 素材的宽高比（宽 / 高），保留 4 位小数；没有尺寸信息时为 undefined。 */
export function assetAspectRatio(asset: { width?: number | null; height?: number | null }): number | undefined {
  return asset.width && asset.height ? Math.round((asset.width / asset.height) * 10000) / 10000 : undefined;
}

/**
 * 素材是怎么放进画布的。full：尺寸够用，不打扰；shrunk：为了避开已有元素缩得比较小；
 * overlay：缩到看不清也没有空位，叠放在安全区中央（盖在上层，由用户调整）。
 */
export type AssetPlacement = "full" | "shrunk" | "overlay";

/** 场景里已有元素的包围盒（画布坐标），用来给新素材找空位。 */
export interface ElementBox {
  id: string;
  x: number;
  y: number;
  width: number;
  height: number;
}

/**
 * 安全区（与设计令牌 safeArea、SceneRenderer 的 clampToSafeArea 同一口径）：
 * left / right 是左右内缩的距离，top / bottom 是上、下边界的 y 坐标。
 */
export interface SafeArea {
  left: number;
  right: number;
  top: number;
  bottom: number;
}

type Box = { x: number; y: number; width: number; height: number };

/** 素材高度上限占安全区高度的比例：给标题、说明与字幕留出地方。 */
const MAX_HEIGHT_RATIO = 0.5;
/** 自上而下找空位时的步长，以及与上方元素之间留出的间距（画布坐标）。 */
const PLACEMENT_STEP = 24;
const PLACEMENT_GAP = 16;
/** 每次放不下时缩小的比例；缩到这个最小高度以下还放不下就不再缩了，再小就看不清。 */
const SHRINK = 0.88;
const MIN_HEIGHT = 140;
/** 缩到这个比例以下才放得下，就算「缩着放」：宿主据此提示用户版式空间不足；只缩一两档不算。 */
const USEFUL_SCALE = 0.6;

function overlaps(a: Box, b: Box): boolean {
  return a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;
}

/**
 * 把素材摆进画布：在安全区内水平居中、按原始宽高比缩放（高度最多占安全区的一半），
 * 没有尺寸信息时按 16:9。
 *
 * 位置避开场景里已有的元素：在安全区内自上而下找第一个不与任何元素相交的位置
 * （候选位置除了步进网格，还有紧贴某个元素底边的位置，所以通常正好落在标题下方）；
 * 放不下就按比例缩小一点再找，缩到看不清为止——插进来的素材不会一上来就盖住标题和说明。
 * 实在放不下时回到安全区中央（它叠在最上层，用户可以再拖动或调整）。
 * 按元素的盒子判断重叠，与布局检查（validateLayout）同一口径：检查认为重叠的地方这里也不放。
 * 放在其它元素之后（渲染时叠在上面），id 不与现有元素冲突。
 * 返回 placement 说明是怎么放下的，宿主据此提示用户（shrunk / overlay 时版式需要调整）。
 * safeArea 来自设计令牌（DESIGN_TOKENS.safeArea），由调用方传入；seed 是 id 里的随机串，测试时给确定值。
 */
export function assetElement(
  asset: Pick<Asset, "kind" | "src" | "width" | "height">,
  canvas: { width: number; height: number; safeArea: SafeArea },
  existing: readonly ElementBox[] = [],
  seed: number = Math.floor(Math.random() * 0xffff),
): { element: AssetElement; placement: AssetPlacement } {
  if (asset.kind === "audio") throw new Error("音频素材不能插入画布");
  const area = canvas.safeArea;
  const availableWidth = Math.max(1, canvas.width - area.left - area.right);
  const range = Math.max(1, area.bottom - area.top);
  const maxHeight = range * MAX_HEIGHT_RATIO;
  const ratio = asset.width && asset.height ? asset.width / asset.height : 16 / 9;

  const sizeAt = (scale: number): Box => {
    let width = availableWidth * scale;
    let height = width / ratio;
    if (height > maxHeight * scale) {
      height = maxHeight * scale;
      width = height * ratio;
    }
    return { x: 0, y: 0, width: Math.round(width), height: Math.round(height) };
  };

  let placed: Box | null = null;
  let scale = 1;
  for (; scale > 0.05; scale *= SHRINK) {
    const { width, height } = sizeAt(scale);
    if (height < MIN_HEIGHT) break;
    const x = Math.round(area.left + (availableWidth - width) / 2);
    const lowest = area.top + range - height;
    const starts = new Set<number>();
    for (let y = area.top; y <= lowest; y += PLACEMENT_STEP) starts.add(y);
    for (const box of existing) {
      const y = box.y + box.height + PLACEMENT_GAP;
      if (y >= area.top && y <= lowest) starts.add(y);
    }
    for (const top of [...starts].sort((a, b) => a - b)) {
      const candidate = { x, y: Math.round(top), width, height };
      if (!existing.some((box) => overlaps(candidate, box))) {
        placed = candidate;
        break;
      }
    }
    if (placed) break;
  }
  let placement: AssetPlacement = "shrunk";
  if (!placed) {
    placement = "overlay";
    const { width, height } = sizeAt(1);
    placed = {
      x: Math.round(area.left + (availableWidth - width) / 2),
      y: Math.round(area.top + (range - height) / 2),
      width,
      height,
    };
  }

  const short = seed.toString(16).padStart(4, "0");
  let id = `${asset.kind}_${short}`;
  let attempt = 1;
  while (existing.some((box) => box.id === id)) id = `${asset.kind}_${short}_${attempt++}`;

  if (scale >= USEFUL_SCALE) placement = "full";
  const aspectRatio = asset.kind === "image" ? assetAspectRatio(asset) : undefined;
  return {
    element: {
      id,
      type: asset.kind,
      props: { ...placed, src: asset.src, fit: "contain", ...(aspectRatio ? { aspectRatio } : {}) },
    },
    placement,
  };
}
