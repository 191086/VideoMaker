import { DESIGN_TOKENS, type StylePreset } from "@videomaker/scene-dsl";
import { createTokens, type DesignTokens } from "./tokens";

/**
 * 设计令牌的接入点。
 *
 * 令牌本身定义在 scene-dsl 的 tokens/design-tokens.json（TS 与 Python 共用），
 * 这里把它接到渲染侧：组件、字幕层与布局原型只消费 DesignTokens，不出现硬编码的视觉值。
 */

/** 默认样式预设下的令牌：安全区钳制、文本度量等与场景样式无关的场合使用。 */
export const BASE_TOKENS: DesignTokens = createTokens(DESIGN_TOKENS);

/** 按场景的样式预设与画布解析令牌。配色即时生效；字阶按 fontScale 换算；画布决定画幅（安全区、分区与布局几何）。 */
export const resolveTokens = (style?: StylePreset, canvas?: { width: number; height: number }): DesignTokens =>
  style === undefined && canvas === undefined ? BASE_TOKENS : createTokens(DESIGN_TOKENS, style, canvas);
