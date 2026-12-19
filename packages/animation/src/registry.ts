import type { ComponentType } from "react";
import type { ElementOf, ElementType, SceneElement } from "@videomaker/scene-dsl";
import type { ElementState } from "./state";
import type { DesignTokens, ResolvedElement } from "./tokens";

export interface ElementComponentProps<T extends ElementType = ElementType> {
  /** 元素的令牌引用已解析：颜色是具体色值，fontSize 是具体像素（未设置时为 undefined）。 */
  element: ResolvedElement<ElementOf<T>>;
  state: ElementState;
  /** 当前时间（秒），供需要自行做时间相关计算的组件使用。 */
  time: number;
  /**
   * 由 SceneRenderer 按场景样式预设注入的设计令牌。
   * 组件的默认颜色、字号、间距、圆角、描边宽度只能来自这里，不得硬编码。
   */
  tokens: DesignTokens;
}

/**
 * 动画组件在自身局部坐标系内以 (0,0) 为左上角绘制；
 * 位移、缩放与透明度由 SceneRenderer 根据 ElementState 统一施加。
 * 例外：`arrow` 使用画布绝对坐标（x1,y1,x2,y2），SceneRenderer 会按位移增量平移它。
 */
export type ElementComponent<T extends ElementType = ElementType> = ComponentType<ElementComponentProps<T>>;

const registry = new Map<ElementType, ElementComponent>();

export function registerElement<T extends ElementType>(type: T, component: ElementComponent<T>): void {
  registry.set(type, component as unknown as ElementComponent);
}

export function getElementComponent(type: string): ElementComponent | undefined {
  return registry.get(type as ElementType);
}

export function listElementComponents(): string[] {
  return [...registry.keys()];
}

/** 元素的包围盒（画布坐标）。几何不受令牌影响，解析前后均可传入。 */
export function elementBounds(element: SceneElement): { x: number; y: number; width: number; height: number } {
  if (element.type === "arrow") {
    return {
      x: Math.min(element.props.x1, element.props.x2),
      y: Math.min(element.props.y1, element.props.y2),
      width: Math.max(1, Math.abs(element.props.x2 - element.props.x1)),
      height: Math.max(1, Math.abs(element.props.y2 - element.props.y1)),
    };
  }
  const { x, y, width, height } = element.props;
  return { x, y, width, height };
}
