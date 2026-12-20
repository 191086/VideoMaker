import type { SceneAnimation, SceneElement } from "@videomaker/scene-dsl";
// 带 .ts 扩展名：本模块被 node:test 直接加载（motion.test.ts），Node 不推断扩展名。
import { lerp, progressOf } from "./timing.ts";

/**
 * 运动基元（PRD §5.3.8）：track / morph / camera 的逐帧求值（纯函数）。
 *
 * 元素级动画（move / fade_in / …）作用于单个元素的状态（state.ts）；这三个基元超出
 * 单元素模型——track 同时驱动多个元素、morph 跨元素变换、camera 移动整个视窗——
 * 所以在渲染前按时间把结果合并进元素 props（track / morph，组件实现无感知）或算出
 * 场景视窗（camera）。预览与成片共用同一求值，插值结果一致。
 *
 * 这些基元不进 resolveElementState：SceneRenderer 在按元素过滤动画时要把它们排除，
 * 否则 per-element 的状态求值会读到无法理解的动画类型。
 */

export interface CameraView {
  x: number;
  y: number;
  width: number;
  height: number;
}

/**
 * camera 动画在 time 时刻的视窗。没有 camera 动画时是全景（画布原样，viewBox 不变）；
 * 多段 camera 链式衔接——每段从上一个的终点（或全景）平滑过渡到自己的 view，
 * 与 move 的链式语义一致。
 */
export function resolveCameraView(
  animations: SceneAnimation[],
  canvas: { width: number; height: number },
  time: number,
): CameraView {
  const full: CameraView = { x: 0, y: 0, width: canvas.width, height: canvas.height };
  const cameras = animations.filter((anim) => anim.type === "camera").sort((a, b) => a.start - b.start);
  let view = full;
  for (const cam of cameras) {
    if (time < cam.start) break;
    if (cam.type !== "camera") continue;
    const p = progressOf(time, cam);
    view = {
      x: lerp(view.x, cam.view.x, p),
      y: lerp(view.y, cam.view.y, p),
      width: lerp(view.width, cam.view.width, p),
      height: lerp(view.height, cam.view.height, p),
    };
  }
  return view;
}

/** camera 视窗对应的 SVG viewBox 字符串；全景（画布原样）时返回 undefined。 */
export function viewBoxOf(
  view: CameraView,
  canvas: { width: number; height: number },
): string | undefined {
  const isFull =
    view.x === 0 && view.y === 0 && view.width === canvas.width && view.height === canvas.height;
  return isFull ? undefined : `${view.x} ${view.y} ${view.width} ${view.height}`;
}

/**
 * 字幕层不跟随 camera（屏幕 UI 贴住视窗的相对位置）：把字幕的画布坐标映射进当前视窗。
 * 全景时是恒等变换（返回 undefined，不加 transform）。
 */
export function cameraSubtitleTransform(
  view: CameraView,
  canvas: { width: number; height: number },
): string | undefined {
  const isFull =
    view.x === 0 && view.y === 0 && view.width === canvas.width && view.height === canvas.height;
  if (isFull) return undefined;
  const sx = view.width / canvas.width;
  const sy = view.height / canvas.height;
  return `translate(${view.x} ${view.y}) scale(${sx} ${sy})`;
}

/** track 的文本模板：{t} 替换成当前参数值（decimals 控制小数位）。 */
function trackText(format: string, t: number, decimals: number | undefined): string {
  return format.replace(/\{t\}/g, t.toFixed(decimals ?? 2));
}

/** morph 支持连续插值的数值属性；text 在进度中点切换（KaTeX / 文本无法渐进变形）。 */
const MORPH_NUMERIC_PROPS = ["x", "y", "width", "height"] as const;

/**
 * 把 track / morph 动画在 time 时刻的结果合并进元素 props，返回新的元素数组
 * （未被触碰的元素保持原引用）。只在动画开始后生效；进度由 timing 的缓动驱动。
 * 泛型保留输入的元素类型：调用方传入的往往是令牌解析后的元素（fontSize 已是数字）。
 */
export function applyMotionOverrides<E extends SceneElement>(
  elements: E[],
  animations: SceneAnimation[],
  time: number,
): E[] {
  const byId = new Map(elements.map((element) => [element.id, element] as const));
  /** element.id → (prop → 新值)。用 Map 保持每帧的覆盖顺序确定。 */
  const overrides = new Map<string, Map<string, unknown>>();
  /** 被 morph 替代的元素：动画开始后不再单独渲染。 */
  const consumed = new Set<string>();

  const sorted = [...animations].sort((a, b) => a.start - b.start);
  for (const anim of sorted) {
    if (time < anim.start) continue;
    if (anim.type === "track") {
      const p = progressOf(time, anim);
      const t = lerp(anim.from, anim.to, p);
      for (const driven of anim.driven) {
        if (!byId.has(driven.element)) continue;
        if (driven.format !== undefined) {
          setValue(overrides, driven.element, driven.prop, trackText(driven.format, t, driven.decimals));
        } else if (driven.from !== undefined && driven.to !== undefined) {
          setValue(overrides, driven.element, driven.prop, lerp(driven.from, driven.to, p));
        }
      }
    } else if (anim.type === "morph") {
      const from = byId.get(anim.target);
      const to = byId.get(anim.toElement);
      if (!from || !to) continue;
      const p = progressOf(time, anim);
      for (const prop of MORPH_NUMERIC_PROPS) {
        const a = from.props[prop];
        const b = to.props[prop];
        if (typeof a === "number" && typeof b === "number") {
          setValue(overrides, anim.target, prop, lerp(a, b, p));
        }
      }
      if (p >= 0.5) {
        const targetText = (from.props as { text?: unknown }).text;
        const toText = (to.props as { text?: unknown }).text;
        if (typeof targetText === "string" && typeof toText === "string" && targetText !== toText) {
          setValue(overrides, anim.target, "text", toText);
        }
      }
      consumed.add(anim.toElement);
    }
  }

  if (overrides.size === 0 && consumed.size === 0) return elements;
  return elements
    .filter((element) => !consumed.has(element.id))
    .map((element) => {
      const patch = overrides.get(element.id);
      if (!patch || patch.size === 0) return element;
      return { ...element, props: applyPatch(element.props, patch) } as E;
    });
}

function setValue(
  overrides: Map<string, Map<string, unknown>>,
  elementId: string,
  prop: string,
  value: unknown,
): void {
  let patch = overrides.get(elementId);
  if (!patch) {
    patch = new Map();
    overrides.set(elementId, patch);
  }
  patch.set(prop, value);
}

/**
 * 把 patch 应用到 props：键里的点表示嵌套路径（track 驱动 "focus.row" 滑动卷积核窗口）。
 * 每帧为被触碰的嵌套对象建新对象，不被触碰的引用保持不变。
 */
function applyPatch(props: Record<string, unknown>, patch: Map<string, unknown>): Record<string, unknown> {
  let result = props;
  for (const [key, value] of patch) {
    const path = key.split(".");
    if (path.length === 1) {
      if (result === props) result = { ...props };
      result[path[0]] = value;
      continue;
    }
    const [head, ...rest] = path;
    const base = (result === props ? { ...props } : result) as Record<string, unknown>;
    base[head] = deepSet(base[head], rest, value);
    result = base;
  }
  return result;
}

function deepSet(value: unknown, path: string[], next: unknown): unknown {
  if (path.length === 0) return next;
  const source = typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
  const clone = { ...source };
  clone[path[0]] = deepSet(clone[path[0]], path.slice(1), next);
  return clone;
}
