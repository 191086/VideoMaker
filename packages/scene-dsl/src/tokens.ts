import raw from "../tokens/design-tokens.json";

/**
 * 设计令牌（PRD §7.2）：风格的最小单位，所有渲染代码的硬契约。
 *
 * 唯一事实来源是 tokens/design-tokens.json：TS 侧经本模块读取，
 * Python 侧由 apps/api/app/core/tokens.py 读取同一文件。组件、布局原型与 Scene DSL
 * 只能引用这里的令牌，不得硬编码色值、字号、间距与动效时长。
 */
export const DESIGN_TOKENS = raw;

export type ColorTokenName = keyof typeof raw.color;
export const COLOR_TOKEN_NAMES = Object.keys(raw.color) as ColorTokenName[];

export type TypeTokenName = keyof typeof raw.type;
export const TYPE_TOKEN_NAMES = Object.keys(raw.type) as [TypeTokenName, ...TypeTokenName[]];

export type PaletteName = keyof typeof raw.palettes;
export const PALETTE_NAMES = Object.keys(raw.palettes) as [PaletteName, ...PaletteName[]];

/** 随配色（palette）变化的强调色角色；其余颜色令牌在所有配色下保持不变。 */
export type AccentRole = keyof typeof raw.palettes.emerald.colors;

export type MotionPresetName = keyof typeof raw.motion;
export const MOTION_PRESET_NAMES = Object.keys(raw.motion) as [MotionPresetName, ...MotionPresetName[]];

export type DensityPresetName = keyof typeof raw.density;
export const DENSITY_PRESET_NAMES = Object.keys(raw.density) as [DensityPresetName, ...DensityPresetName[]];

const HEX_COLOR = /^#(?:[\da-fA-F]{3}|[\da-fA-F]{6}|[\da-fA-F]{8})$/;
/** 非颜色令牌、但合法的 CSS 关键字（例如 stroke: "none"）。 */
const COLOR_KEYWORDS = new Set(["none", "transparent", "currentColor"]);

const has = (object: object, key: string) => Object.prototype.hasOwnProperty.call(object, key);

export const isColorToken = (value: string): value is ColorTokenName => has(raw.color, value);
export const isTypeToken = (value: string): value is TypeTokenName => has(raw.type, value);

/** 颜色字段合法值：颜色令牌名、#RGB / #RRGGBB / #RRGGBBAA，或少数 CSS 关键字。 */
export const isColorValue = (value: string): boolean => isColorToken(value) || HEX_COLOR.test(value) || COLOR_KEYWORDS.has(value);

/** 供校验报错与 LLM 目录使用的令牌名清单。 */
export const COLOR_TOKEN_HELP = COLOR_TOKEN_NAMES.join("、");
export const TYPE_TOKEN_HELP = TYPE_TOKEN_NAMES.join("、");
