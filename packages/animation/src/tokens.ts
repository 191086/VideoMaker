import type {
  DESIGN_TOKENS,
  ColorTokenName,
  EasingType,
  LayoutDensity,
  MotionType,
  Scene,
  SceneElement,
  StylePalette,
  StylePreset,
  TypeTokenName,
} from "@videomaker/scene-dsl";

/**
 * 设计令牌的运行时形态（纯函数，不读取任何环境）。
 *
 * scene-dsl 的 tokens/design-tokens.json 是唯一事实来源；这里把它整理成组件可直接消费的
 * 平铺对象，并按场景的样式预设合并配色、换算字阶。本模块只做类型导入，
 * 便于在 Node 测试里直接传入原始数据验证，不依赖打包器。
 */

export type RawTokens = typeof DESIGN_TOKENS;

/** CSS font-weight 取值。 */
export type FontWeightName = "normal" | "medium" | "bold";

export interface DesignTokens {
  /** 当前配色。 */
  palette: StylePalette;
  /** 字号缩放倍率：已作用于 type。 */
  fontScale: number;
  canvas: { width: number; height: number };
  safeArea: { left: number; right: number; top: number; bottom: number };
  zones: RawTokens["zones"];
  /** 当前画幅（frames 的键）；顶层那一组竖屏令牌对应的画幅由画布尺寸约分得到。 */
  frame: string;
  /** 当前画幅下布局原型的几何。 */
  layouts: RawTokens["layouts"];
  /** 已按配色合并的颜色令牌；元素里的令牌名在这里查表得到色值。 */
  color: Record<ColorTokenName, string>;
  font: RawTokens["font"];
  /** 未缩放的基础字阶（px）：布局原型物化字号时使用。 */
  typeBase: Record<TypeTokenName, number>;
  /** 已按字号缩放换算的字阶（px，整数）。 */
  type: Record<TypeTokenName, number>;
  lineHeight: RawTokens["lineHeight"];
  weight: Record<keyof RawTokens["weight"], FontWeightName>;
  space: RawTokens["space"];
  radius: RawTokens["radius"];
  stroke: RawTokens["stroke"];
  easing: Record<keyof RawTokens["easing"], EasingType>;
  duration: RawTokens["duration"];
  stagger: number;
  /** 布局密度 → 字号倍率。 */
  density: Record<LayoutDensity, number>;
  /** 动效强度 → 动画时间窗口倍率。 */
  motion: Record<MotionType, number>;
}

const DEFAULT_PALETTE: StylePalette = "emerald";

const has = (object: object, key: string) => Object.prototype.hasOwnProperty.call(object, key);

/** 画布对应的画幅名：尺寸与 frames 里某个画幅的画布一致时用它，否则为 null（顶层的默认画幅）。 */
export function frameOfCanvas(raw: RawTokens, canvas?: { width: number; height: number }): string | null {
  if (!canvas) return null;
  const frames = raw.frames as Record<string, { canvas: RawTokens["canvas"] }>;
  return (
    Object.keys(frames).find((name) => {
      const frame = frames[name];
      return frame !== undefined && frame.canvas.width === canvas.width && frame.canvas.height === canvas.height;
    }) ?? null
  );
}

/** 画幅名 → 画布；没登记的画幅（或没给）取顶层默认画布。 */
export function canvasOfFrame(raw: RawTokens, frame?: string | null): RawTokens["canvas"] {
  const named = frame
    ? (raw.frames as Record<string, { canvas: RawTokens["canvas"] } | undefined>)[frame]
    : undefined;
  return named?.canvas ?? raw.canvas;
}

/** 默认画幅的名字：由顶层画布尺寸约分得到（1080×1920 → "9:16"）。 */
export function defaultFrameName(raw: RawTokens): string {
  const gcd = (a: number, b: number): number => (b === 0 ? a : gcd(b, a % b));
  const divisor = gcd(raw.canvas.width, raw.canvas.height);
  return `${raw.canvas.width / divisor}:${raw.canvas.height / divisor}`;
}

/**
 * 由原始令牌与场景的样式预设得到可用令牌；缺省或非法的预设回退到默认值。
 * 给出画布时按画幅切换画布、安全区、分区与布局原型的几何（与 Python 的 resolve_tokens 等价）。
 */
export function createTokens(raw: RawTokens, style?: StylePreset, canvas?: { width: number; height: number }): DesignTokens {
  const palette: StylePalette = style?.palette && has(raw.palettes, style.palette) ? style.palette : DEFAULT_PALETTE;
  const frame = frameOfCanvas(raw, canvas);
  const frameTokens = frame ? (raw.frames as unknown as Record<string, Partial<RawTokens>>)[frame] : undefined;
  const requested = style?.fontScale;
  const fontScale = typeof requested === "number" && Number.isFinite(requested) && requested > 0 ? requested : 1;

  const color = {} as Record<ColorTokenName, string>;
  for (const name of Object.keys(raw.color) as ColorTokenName[]) color[name] = raw.color[name].value;
  Object.assign(color, raw.palettes[palette].colors);

  const typeBase = {} as Record<TypeTokenName, number>;
  const type = {} as Record<TypeTokenName, number>;
  for (const name of Object.keys(raw.type) as TypeTokenName[]) {
    typeBase[name] = raw.type[name].value;
    type[name] = Math.round(raw.type[name].value * fontScale);
  }

  return {
    palette,
    fontScale,
    canvas: frameTokens?.canvas ?? raw.canvas,
    safeArea: frameTokens?.safeArea ?? raw.safeArea,
    zones: frameTokens?.zones ?? raw.zones,
    frame: frame ?? defaultFrameName(raw),
    layouts: frameTokens?.layouts ?? raw.layouts,
    color,
    font: raw.font,
    typeBase,
    type,
    lineHeight: raw.lineHeight,
    // JSON 推导不出字面量类型；取值范围由 tokens.test.ts 与 Python 侧校验。
    weight: raw.weight as DesignTokens["weight"],
    space: raw.space,
    radius: raw.radius,
    stroke: raw.stroke,
    easing: raw.easing as DesignTokens["easing"],
    duration: raw.duration,
    stagger: raw.stagger,
    density: raw.density,
    motion: raw.motion,
  };
}

/** 颜色令牌名 → 色值；已经是色值（或未知名称）时原样返回。 */
export function resolveColor(value: string | undefined, tokens: DesignTokens): string | undefined {
  if (value === undefined) return undefined;
  const resolved = (tokens.color as Record<string, unknown>)[value];
  return typeof resolved === "string" ? resolved : value;
}

/** 字阶令牌名 → 像素；数字原样返回，未知名称返回 undefined（由组件回退到默认字阶）。 */
export function resolveFontSize(value: number | string | undefined, tokens: DesignTokens): number | undefined {
  if (typeof value !== "string") return value;
  const resolved = (tokens.type as Record<string, unknown>)[value];
  return typeof resolved === "number" ? resolved : undefined;
}

const COLOR_KEYS = ["color", "stroke", "fill", "bracketColor"] as const;

/** 解析后的元素：颜色都是具体色值，fontSize 是具体像素。 */
export type ResolvedProps<P> = P & { fontSize?: number };
// 需要对联合类型逐成员分发，否则 Omit 会把整个联合压成一个对象。
type ResolveElement<E extends SceneElement> = E extends unknown ? Omit<E, "props"> & { props: ResolvedProps<E["props"]> } : never;
export type ResolvedElement<E extends SceneElement = SceneElement> = ResolveElement<E>;
export type ResolvedScene = Omit<Scene, "elements"> & { elements: ResolvedElement[] };

/**
 * 把场景里所有令牌引用解析为具体值：元素的颜色 / 字号与画布背景。
 * 只在场景或样式预设变化时执行一次，与播放时间无关，所以逐帧渲染不产生额外开销。
 */
export function resolveSceneTokens(scene: Scene, tokens: DesignTokens): ResolvedScene {
  const background = resolveColor(scene.canvas.background, tokens) ?? scene.canvas.background;
  return {
    ...scene,
    canvas: { ...scene.canvas, background },
    elements: scene.elements.map((element): ResolvedElement => {
      const props: Record<string, unknown> = { ...element.props };
      let changed = false;
      for (const key of COLOR_KEYS) {
        const value = props[key];
        if (typeof value !== "string") continue;
        const resolved = resolveColor(value, tokens);
        if (resolved !== value) {
          props[key] = resolved;
          changed = true;
        }
      }
      if (typeof props.fontSize === "string") {
        props.fontSize = resolveFontSize(props.fontSize, tokens);
        changed = true;
      }
      return changed ? ({ ...element, props } as ResolvedElement) : (element as unknown as ResolvedElement);
    }),
  };
}
