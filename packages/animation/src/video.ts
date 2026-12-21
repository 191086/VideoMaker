import type { ElementOf } from "@videomaker/scene-dsl";
import type { ElementState } from "./state";
import type { ResolvedScene } from "./tokens";

/**
 * 视频元素（DSL type: `video`）的媒体引用与布局换算。
 *
 * 视频不能画在 SVG 里（Remotion 成片要求确定性的逐帧提取，预览用的是 HTML video），
 * 所以视频由宿主注入的渲染器画在 SVG 下方的一层，位置与 SVG 内同元素的变换严格对应。
 * 这里只放纯函数，预览与成片共用同一套换算。
 */

/** 媒体库引用前缀：`media://<对象 key>`，由宿主解析成预览地址或成片静态文件。 */
export const MEDIA_SCHEME = "media://";

export function isMediaRef(src: string | undefined): boolean {
  return typeof src === "string" && src.startsWith(MEDIA_SCHEME);
}

/** 去掉 media:// 前缀后的对象 key；不是媒体引用时原样返回。 */
export function mediaKeyOf(src: string): string {
  return isMediaRef(src) ? src.slice(MEDIA_SCHEME.length) : src;
}

/**
 * 对象 key 落成文件名：路径分隔符压成 `__`，其余非常规字符压成 `_`，
 * 避免宿主静态目录下再建子目录，也保证结果不会逃出静态目录。中文等文字保留。
 */
export function mediaFileName(key: string): string {
  return key
    .split("/")
    .map((segment) => segment.replace(/[^\p{L}\p{N}._-]+/gu, "_"))
    .join("__");
}

export interface VideoOverlayBox {
  left: string;
  top: string;
  width: string;
  height: string;
  transform: string;
  opacity: number;
}

/**
 * 视频层盒子：位置与尺寸是相对画布的百分比；位移是相对元素自身尺寸的百分比，
 * 缩放以中心为原点——与 SceneRenderer 给 SVG 元素施加的
 * `translate(cx cy) scale(s) translate(-w/2 -h/2)` 完全对应。
 * camera 视窗（PRD §5.3.8）生效时，元素坐标先映射进视窗再换算百分比，
 * 与 SVG viewBox 的推拉摇移保持同一变换；缺省（全景）与原换算一致。
 */
export function videoOverlayBox(
  element: ElementOf<"video">,
  state: ElementState,
  canvas: { width: number; height: number },
  view?: { x: number; y: number; width: number; height: number },
): VideoOverlayBox {
  const { x, y, width, height } = element.props;
  const bounds = view ?? { x: 0, y: 0, width: canvas.width, height: canvas.height };
  const pct = (value: number, base: number) => `${(value / base) * 100}%`;
  const dx = ((state.x - x) / width) * 100;
  const dy = ((state.y - y) / height) * 100;
  return {
    left: pct(x - bounds.x, bounds.width),
    top: pct(y - bounds.y, bounds.height),
    width: pct(width, bounds.width),
    height: pct(height, bounds.height),
    transform: `translate(${dx}% ${dy}%) scale(${state.scale})`,
    opacity: state.opacity,
  };
}

/** 视频时长对齐到场景时间轴：场景的 0 秒对应视频的第 startAt 秒。 */
export function videoTimeAt(startAt: number, time: number): number {
  return Math.max(0, startAt + time);
}

/**
 * 把场景里 image / video 的 src 解析成宿主可用的地址（例如 `media://key` → 预览地址）。
 * 只在场景或解析函数变化时执行一次，与播放时间无关。
 */
export function resolveSceneMedia(
  scene: ResolvedScene,
  resolve: ((src: string) => string) | undefined,
): ResolvedScene {
  if (!resolve) return scene;
  type AnyElement = ResolvedScene["elements"][number];
  const elements = scene.elements.map((element) =>
    element.props.src && (element.type === "image" || element.type === "video")
      ? ({ ...element, props: { ...element.props, src: resolve(element.props.src) } } as AnyElement)
      : element,
  );
  return { ...scene, elements };
}
