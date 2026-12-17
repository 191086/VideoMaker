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
