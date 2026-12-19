/**
 * 竖屏 1080×1920 的设计 token。
 *
 * 组件只消费这里的 token，避免字号 / 间距 / 配色散落在各处。
 * 所有数值单位均为画布像素（与 Scene DSL 一致）。
 */

export const CANVAS_WIDTH = 1080;
export const CANVAS_HEIGHT = 1920;

/** 画面安全区：避开竖屏平台的状态栏、底部操作条与字幕层。 */
export const SAFE_AREA = {
  left: 60,
  right: 60,
  top: 140,
  bottom: 1480,
} as const;

/** 纵向内容分区（与 prompt 中的安全区约定保持一致）。 */
export const ZONES = {
  /** 镜头标题区。 */
  title: { x: 80, y: 200, width: 920, height: 130 },
  /** 主体内容区。 */
  body: { x: 80, y: 360, width: 920, height: 1100 },
  /** 字幕区：场景元素不得进入。 */
  subtitle: { x: 80, y: 1520, width: 920, height: 240 },
} as const;

/** 竖屏字号阶梯。 */
export const TYPE = {
  /** 首屏大标题 / hero headline。 */
  display: 88,
  /** 镜头标题、公式主行。 */
  title: 56,
  /** 副标题、字幕、节点标题。 */
  subtitle: 40,
  /** 正文、注释。 */
  body: 32,
  /** 次要说明、图表轴标签。 */
  caption: 24,
  /** 坐标刻度等最小可读文字。 */
  tick: 20,
} as const;

export const LINE_HEIGHT = {
  tight: 1.15,
  normal: 1.3,
  loose: 1.5,
} as const;

export const FONT = {
  sans: "Inter, 'PingFang SC', 'Microsoft YaHei', sans-serif",
  math: "'STIX Two Math', 'Times New Roman', 'Songti SC', serif",
} as const;

/** 语义配色：深色背景上的冷色主调 + 暖色强调。 */
export const COLOR = {
  background: "#0E1116",
  text: "#F9FAFB",
  muted: "#94A3B8",
  dim: "#64748B",
  panel: "#1F2937",
  border: "#334155",
  accent: "#34D399",
  accentWarm: "#F59E0B",
  accentBlue: "#60A5FA",
  danger: "#F87171",
} as const;

/** 间距阶梯。 */
export const SPACE = {
  xs: 8,
  sm: 16,
  md: 24,
  lg: 40,
  xl: 64,
} as const;

/** 统一的缓动名称，供布局默认动画使用（与 DSL EASING_TYPES 对齐）。 */
export const EASING = {
  standard: "ease_in_out",
  enter: "ease_out",
  exit: "ease_in",
  linear: "linear",
} as const;
