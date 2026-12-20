import type { Scene, SceneElement } from "@videomaker/scene-dsl";

export interface Point {
  x: number;
  y: number;
}

/**
 * 平移元素（编辑器拖动落盘）。
 *
 * - 盒状元素：改 props.x / props.y；arrow：连同两个绝对端点一起平移；
 * - 作用于该元素的所有 move 动画终点同样平移，使整条运动轨迹随元素移动而不变形，
 *   因此在时间轴任意位置拖动都是所见即所得。
 *
 * 位移对齐到整像素，避免拖动产生长小数。
 */
export function translateElement(scene: Scene, elementId: string, delta: Point): Scene {
  const dx = Math.round(delta.x);
  const dy = Math.round(delta.y);
  return {
    ...scene,
    elements: scene.elements.map((element) => (element.id === elementId ? shiftElement(element, dx, dy) : element)),
    animations: scene.animations.map((anim) =>
      anim.target === elementId && anim.type === "move" ? { ...anim, to: { x: anim.to.x + dx, y: anim.to.y + dy } } : anim,
    ),
  };
}

function shiftElement(element: SceneElement, dx: number, dy: number): SceneElement {
  if (element.type === "arrow") {
    const { x, y, x1, y1, x2, y2 } = element.props;
    return {
      ...element,
      props: { ...element.props, x: x + dx, y: y + dy, x1: x1 + dx, y1: y1 + dy, x2: x2 + dx, y2: y2 + dy },
    };
  }
  // 其余类型的 props 都含 x / y。展开会丢失 type 与 props 的关联，TS 无法证明结果仍是合法联合成员，
  // 但这里只改了两个数值字段，断言是可靠的。
  const { x, y } = element.props;
  return { ...element, props: { ...element.props, x: x + dx, y: y + dy } } as SceneElement;
}

/** 元素盒（画布坐标）。 */
export interface ElementBox extends Point {
  width: number;
  height: number;
}

export type Corner = "nw" | "ne" | "sw" | "se";

/** 四个角的缩放光标：与被拖动方向的斜率一致。 */
export const RESIZE_CURSORS: Record<Corner, string> = {
  nw: "nwse-resize",
  se: "nwse-resize",
  ne: "nesw-resize",
  sw: "nesw-resize",
};

/**
 * 拖动角柄缩放（纯几何）：被拖的角跟着指针走，对面的角保持不动；
 * lockRatio 时按原宽高比等比缩放，取两个方向里变化幅度更大的那个。
 * 结果对齐到整像素，宽高至少 1。
 */
export function resizeFromCorner(box: ElementBox, corner: Corner, delta: Point, lockRatio: boolean): ElementBox {
  const west = corner === "nw" || corner === "sw";
  const north = corner === "nw" || corner === "ne";
  // 指针相对被拖角的位移：向外拉为正。
  const outwardX = west ? -delta.x : delta.x;
  const outwardY = north ? -delta.y : delta.y;
  let width = Math.max(1, box.width + outwardX);
  let height = Math.max(1, box.height + outwardY);
  if (lockRatio) {
    const alongX = Math.abs(outwardX) / box.width;
    const alongY = Math.abs(outwardY) / box.height;
    const scale = Math.max(
      1 / Math.max(box.width, box.height),
      alongX >= alongY ? width / box.width : height / box.height,
    );
    width = box.width * scale;
    height = box.height * scale;
  }
  width = Math.max(1, Math.round(width));
  height = Math.max(1, Math.round(height));
  return {
    x: west ? box.x + box.width - width : box.x,
    y: north ? box.y + box.height - height : box.y,
    width,
    height,
  };
}

/**
 * 把缩放结果写回场景：只改盒状元素的 x / y / width / height。
 * arrow 没有尺寸（两个绝对端点），原样返回。
 */
export function resizeElement(scene: Scene, elementId: string, box: ElementBox): Scene {
  return {
    ...scene,
    elements: scene.elements.map((element) =>
      element.id === elementId && element.type !== "arrow"
        ? // 只改四个数值字段，断言与 shiftElement 同理。
          ({ ...element, props: { ...element.props, x: box.x, y: box.y, width: box.width, height: box.height } }) as SceneElement
        : element,
    ),
  };
}
