import { z } from "zod";
import {
  COLOR_TOKEN_HELP,
  DENSITY_PRESET_NAMES,
  MOTION_PRESET_NAMES,
  PALETTE_NAMES,
  TYPE_TOKEN_HELP,
  isColorValue,
  isTypeToken,
  type TypeTokenName,
} from "./tokens";

/**
 * Scene DSL —— AI 内容导演与动画引擎之间的标准协议（PRD §5.5）。
 *
 * 约定：
 * - 时间字段统一使用「秒」。
 * - LLM 只负责产出符合本 Schema 的 JSON，不生成可执行代码。
 * - Python 侧（apps/api/app/schemas/scene.py）维护等价校验模型，修改本文件时必须同步。
 * - 修改 Schema 时必须同步提升 DSL_VERSION，并保持向后兼容或提供迁移。
 * - 视觉值来自设计令牌（tokens.ts）：颜色字段写令牌名或 #RRGGBB，字号写令牌名或像素值。
 */
export const DSL_VERSION = "1.6" as const;

const num = z.number();
const positive = z.number().positive();
/** 颜色：设计令牌名（如 "accent"）或十六进制色值；渲染时由 SceneRenderer 解析。 */
const color = z.string().min(1).refine(isColorValue, {
  error: (payload) => `颜色 "${String(payload.value)}" 无效：请使用设计令牌名（${COLOR_TOKEN_HELP}）或 #RRGGBB 色值`,
});
/** 字号：设计令牌名（如 "title"，跟随项目字号缩放）或具体像素值。 */
const fontSize = z
  .custom<number | TypeTokenName>(
    (value) => (typeof value === "number" && value > 0) || (typeof value === "string" && isTypeToken(value)),
    { error: (payload) => `字号 "${String(payload.value)}" 无效：请使用字阶令牌（${TYPE_TOKEN_HELP}）或正数像素值` },
  )
  .optional();
const opacity = z.number().min(0).max(1);
const fontWeight = z.enum(["normal", "medium", "bold"]);
const align = z.enum(["left", "center", "right"]);
const valign = z.enum(["top", "middle", "bottom"]);

const xy = z.object({ x: num, y: num });

/** 所有「盒状」元素共享的几何/样式 props，坐标为画布像素，(x,y) 为左上角。 */
const baseProps = z.object({
  x: num,
  y: num,
  width: positive,
  height: positive,
  stroke: color.optional(),
  fill: color.optional(),
  strokeWidth: positive.optional(),
  opacity: opacity.optional(),
  label: z.string().optional(),
  text: z.string().optional(),
  fontSize,
  fontWeight: fontWeight.optional(),
  color: color.optional(),
  align: align.optional(),
  /** 盒内文本垂直对齐；缺省 top（首行基线在 y + fontSize）。 */
  valign: valign.optional(),
  radius: num.optional(),
});

/** 文本类元素：text 为必填非空字符串。 */
const textProps = baseProps.extend({ text: z.string().min(1) });

/**
 * 公式格式：`latex` 用 KaTeX 排版（出版级数学排版），`unicode` 为纯文本。
 * 缺省时按内容自动识别（含 LaTeX 命令即按 LaTeX 渲染），历史 Unicode 公式不受影响。
 */
export const FORMULA_FORMATS = ["latex", "unicode"] as const;
export type FormulaFormat = (typeof FORMULA_FORMATS)[number];

/** 相对比例：0~1，用于图片标注这类按显示画面定位的坐标。 */
const unit = z.number().min(0).max(1);

/** 坐标范围（数据坐标系），用于坐标系、函数曲线等。 */
const dataRange = {
  xMin: num,
  xMax: num,
  yMin: num,
  yMax: num,
};

/**
 * 已注册的组件类型及其 props Schema（第一阶段第一批组件）。
 * 新增组件时在此登记，并同步加入下方 elementSchema 的联合类型、
 * packages/animation 的组件实现与 apps/api 的 Python 校验模型。
 */
export const ELEMENT_PROP_SCHEMAS = {
  /** 文本 / 标题。 */
  text: textProps,
  /** 数学公式：LaTeX（KaTeX 排版）或 Unicode 数学符号文本。 */
  formula: textProps.extend({ format: z.enum(FORMULA_FORMATS).optional() }),
  /** 检测框 / 矩形区域。 */
  bounding_box: baseProps,
  /** 矩形、圆形、椭圆。 */
  shape: baseProps.extend({
    shape: z.enum(["rect", "circle", "ellipse"]).default("rect"),
  }),
  /** 箭头 / 连线，端点为画布坐标。 */
  arrow: z.object({
    x: num,
    y: num,
    width: positive.optional(),
    height: positive.optional(),
    x1: num,
    y1: num,
    x2: num,
    y2: num,
    stroke: color.optional(),
    strokeWidth: positive.optional(),
    opacity: opacity.optional(),
    label: z.string().optional(),
    head: z.enum(["end", "none", "both"]).default("end"),
  }),
  /** 坐标系（网格 + 轴 + 刻度）。 */
  coordinate_system: baseProps.extend({
    ...dataRange,
    xLabel: z.string().optional(),
    yLabel: z.string().optional(),
    ticks: z.number().int().min(0).max(20).default(8),
  }),
  /** 函数曲线 / 折线，points 使用数据坐标。 */
  function_curve: baseProps.extend({
    ...dataRange,
    points: z.array(xy).min(2),
    smooth: z.boolean().default(false),
    areaFill: z.boolean().default(false),
  }),
  /** 流程图：节点坐标相对元素盒。 */
  flowchart: baseProps.extend({
    nodes: z
      .array(
        z.object({
          id: z.string().min(1),
          label: z.string().min(1),
          x: num,
          y: num,
          width: positive,
          height: positive,
        }),
      )
      .min(1),
    edges: z
      .array(z.object({ from: z.string().min(1), to: z.string().min(1), label: z.string().optional() }))
      .default([]),
    direction: z.enum(["right", "down"]).default("right"),
  }),
  /** 柱状图。 */
  bar_chart: baseProps.extend({
    data: z.array(num).min(1),
    labels: z.array(z.string()).optional(),
    yMax: positive.optional(),
  }),
  /** 矩阵 / Tensor。 */
  matrix: baseProps.extend({
    values: z.array(z.array(num)).min(1),
    bracketColor: color.optional(),
    /** 叠成几层来表现张量的一个维度：缺省 1（平面的矩阵），2~6 时后面的层只画轮廓。 */
    stack: z.number().int().min(1).max(6).optional(),
    /** 各维大小的标注（如 [2, 3, 4]）；省略时不显示。 */
    shape: z.array(z.number().int().positive()).min(1).max(4).optional(),
  }),
  /**
   * 特征图 / 权重矩阵（PRD §5.3.3~5.3.4）：二维数值网格按值深浅着色，表达 Feature Map、
   * Attention 权重、IoU / 置信度矩阵等。focus 是高亮窗口（卷积核位置），可被 track 经
   * "focus.row" / "focus.col" 驱动做窗口滑动。
   */
  /**
   * 代码执行过程（PRD §5.3.6）：等宽逐行 + 行号；`line` 是当前执行行（1-based，0 = 无高亮），
   * 由 track 驱动即为逐行执行的动画。代码片段 ≤ 24 行（可读性）。
   */
  code: baseProps.extend({
    code: z.string().min(1).max(2000),
    line: z.number().min(0).optional(),
    label: z.string().optional(),
  }),
  feature_map: baseProps.extend({
    /** 0~1 的二维网格（每行等长，≤ 16×16）。 */
    values: z.array(z.array(num.min(0).max(1))).min(1),
    /** 高亮窗口：起点 [row, col] 与大小 rows×cols，必须在网格内。 */
    focus: z
      .object({
        row: z.number().int().min(0),
        col: z.number().int().min(0),
        rows: z.number().int().min(1),
        cols: z.number().int().min(1),
      })
      .optional(),
    /** 窗口描边色：设计令牌名或 #RRGGBB；缺省用强调色。 */
    focusColor: color.optional(),
    /** 在格子里显示数值文本（格子太小时会自动省略）。 */
    showValues: z.boolean().optional(),
  }),
  /**
   * 图片：`media://<对象 key>`（素材库上传的图片，由系统解析成预览地址或成片静态文件）或绝对 URL。
   */
  iou_demo: baseProps.extend({
  /** 预测框左上角 x（相对绘图区归一化 0–1，缺省 0.35） */
  predX: z.number().min(0).max(1).optional(),
  /** 预测框左上角 y（0–1，缺省 0.30） */
  predY: z.number().min(0).max(1).optional(),
  /** 预测框宽（0–1，缺省 0.40） */
  predW: z.number().min(0.05).max(1).optional(),
  /** 预测框高（0–1，缺省 0.40） */
  predH: z.number().min(0.05).max(1).optional(),
  /** 真实框左上角 x（0–1，缺省 0.20） */
  gtX: z.number().min(0).max(1).optional(),
  /** 真实框左上角 y（0–1，缺省 0.45） */
  gtY: z.number().min(0).max(1).optional(),
  /** 真实框宽（0–1，缺省 0.40） */
  gtW: z.number().min(0.05).max(1).optional(),
  /** 真实框高（0–1，缺省 0.40） */
  gtH: z.number().min(0.05).max(1).optional(),
  /** 预测框标签文本（缺省 预测框 Pred） */
  predLabel: z.string().optional(),
  /** 真实框标签文本（缺省 真实框 GT） */
  gtLabel: z.string().optional(),
  /** 底部数值条标签（缺省 IoU） */
  iouLabel: z.string().optional(),
  /** 显示的 IoU 数值 0–1（省略时按两框几何自动计算） */
  iouValue: z.number().min(0).max(1).optional(),
  /** 交集填充不透明度 0–1（缺省 0.35） */
  intersectionOpacity: z.number().min(0).max(1).optional(),
  /** 预测框颜色：设计令牌名或 #RRGGBB（缺省 warning） */
  predColor: z.string().optional(),
  /** 真实框颜色：设计令牌名或 #RRGGBB（缺省 success） */
  gtColor: z.string().optional(),
  /** 交集高亮颜色：设计令牌名或 #RRGGBB（缺省 primary） */
  intersectionColor: z.string().optional(),
  }),
  image: baseProps.extend({
    src: z.string().min(1),
    fit: z.enum(["contain", "cover"]).default("contain"),
    /** 图片的宽高比（宽 / 高）。给出后图上标注按 fit 之后的实际画面定位；省略时当作图片铺满元素盒。 */
    aspectRatio: z.number().positive().optional(),
    /** 图上的标注：位置与大小都按「图片实际显示的画面」的相对比例（0~1，左上角为原点）。 */
    annotations: z
      .array(
        z.object({
          x: unit,
          y: unit,
          /** 标注框的宽高；都省略时只画一个点标记。 */
          width: unit.optional(),
          height: unit.optional(),
          text: z.string().min(1),
          /** 场景的第几秒出现（秒）；省略时随图片一起出现。 */
          at: z.number().min(0).optional(),
        }),
      )
      .max(12)
      .optional(),
  }),
  /** 折线图：自带坐标轴的数据折线，可画多条 series；x 轴是等距的类目（不是数值坐标）。 */
  line_chart: baseProps
    .extend({
      /** 每条折线一组数值；各条的下标对应同一个 x 类目，长度必须一致。 */
      series: z.array(z.object({ name: z.string().optional(), values: z.array(num).min(2) })).min(1).max(6),
      /** x 轴的类目标签（与 values 的下标对应）；省略时标出第几个点。 */
      labels: z.array(z.string()).optional(),
      yMin: num.optional(),
      yMax: z.number().positive().optional(),
      xLabel: z.string().optional(),
      yLabel: z.string().optional(),
      showPoints: z.boolean().default(true),
      smooth: z.boolean().default(false),
    })
    .check(
      z.refine((props) => props.series.every((item) => item.values.length === props.series[0]!.values.length), {
        message: "各条 series 的数值个数必须一致",
        path: ["series"],
      }),
    )
    .check(
      z.refine((props) => !props.labels || props.labels.length === props.series[0]!.values.length, {
        message: "labels 的个数必须与每条 series 的数值个数一致",
        path: ["labels"],
      }),
    )
    .check(
      z.refine((props) => props.yMin === undefined || props.yMax === undefined || props.yMin < props.yMax, {
        message: "yMin 必须小于 yMax",
        path: ["yMin"],
      }),
    ),
  /**
   * 视频片段：Manim 数学动画片段，或媒体库 / 远程 URL 的视频（例如模型推理结果）。
   * src 写 `media://<对象 key>`（由系统解析成预览地址或成片静态文件）或绝对 URL；
   * 带 `manim` 时由服务端按模板与参数渲染后回填 src，LLM 不需要自己找视频地址。
   */
  video: baseProps.extend({
    /** 省略时由服务端按 manim 模板渲染后回填；没有 manim 的视频必须自己给出 src。 */
    src: z.string().min(1).optional(),
    fit: z.enum(["contain", "cover"]).default("contain"),
    /** 从视频的第几秒开始对齐场景的 0 秒。 */
    startAt: num.min(0).default(0),
    /** Manim 模板与参数（服务端渲染）；已带 src 的视频不需要。 */
    manim: z
      .object({
        template: z.string().min(1),
        params: z.record(z.string(), z.unknown()).default({}),
      })
      .optional(),
  }),
} satisfies Record<string, z.ZodType>;

export type ElementType = keyof typeof ELEMENT_PROP_SCHEMAS;
export const ELEMENT_TYPES = Object.keys(ELEMENT_PROP_SCHEMAS) as ElementType[];

/** 按 `type` 区分的元素联合类型：未知 type 直接报错并列出可用类型，TS 可按类型精确推导 props。 */
export const elementSchema = z.discriminatedUnion("type", [
  z.object({ id: z.string().min(1), type: z.literal("text"), props: ELEMENT_PROP_SCHEMAS.text.loose() }),
  z.object({ id: z.string().min(1), type: z.literal("formula"), props: ELEMENT_PROP_SCHEMAS.formula.loose() }),
  z.object({ id: z.string().min(1), type: z.literal("bounding_box"), props: ELEMENT_PROP_SCHEMAS.bounding_box.loose() }),
  z.object({ id: z.string().min(1), type: z.literal("shape"), props: ELEMENT_PROP_SCHEMAS.shape.loose() }),
  z.object({ id: z.string().min(1), type: z.literal("arrow"), props: ELEMENT_PROP_SCHEMAS.arrow.loose() }),
  z.object({ id: z.string().min(1), type: z.literal("coordinate_system"), props: ELEMENT_PROP_SCHEMAS.coordinate_system.loose() }),
  z.object({ id: z.string().min(1), type: z.literal("function_curve"), props: ELEMENT_PROP_SCHEMAS.function_curve.loose() }),
  z.object({ id: z.string().min(1), type: z.literal("flowchart"), props: ELEMENT_PROP_SCHEMAS.flowchart.loose() }),
  z.object({ id: z.string().min(1), type: z.literal("bar_chart"), props: ELEMENT_PROP_SCHEMAS.bar_chart.loose() }),
  z.object({ id: z.string().min(1), type: z.literal("line_chart"), props: ELEMENT_PROP_SCHEMAS.line_chart.loose() }),
  z.object({ id: z.string().min(1), type: z.literal("matrix"), props: ELEMENT_PROP_SCHEMAS.matrix.loose() }),
  z.object({ id: z.string().min(1), type: z.literal("feature_map"), props: ELEMENT_PROP_SCHEMAS.feature_map.loose() }),
  z.object({ id: z.string().min(1), type: z.literal("code"), props: ELEMENT_PROP_SCHEMAS.code.loose() }),
  z.object({ id: z.string().min(1), type: z.literal("image"), props: ELEMENT_PROP_SCHEMAS.image.loose() }),
  z.object({ id: z.string().min(1), type: z.literal("iou_demo"), props: ELEMENT_PROP_SCHEMAS.iou_demo.loose() }),
  z.object({ id: z.string().min(1), type: z.literal("video"), props: ELEMENT_PROP_SCHEMAS.video.loose() }),
]);

export type SceneElement = z.output<typeof elementSchema>;
export type ElementOf<T extends ElementType> = Extract<SceneElement, { type: T }>;
export type ElementProps<T extends ElementType = ElementType> = ElementOf<T>["props"];

// ---------------------------------------------------------------------------
// 布局原型（Layout Archetype）
// ---------------------------------------------------------------------------

/**
 * 布局原型：LLM 只选择原型并填写内容槽位，几何由渲染器的原型实现计算。
 * 这是把「猜坐标」从 LLM 手里收回代码的主要手段；elements 绝对坐标保留为 escape hatch。
 */
export const LAYOUT_ARCHETYPES = [
  "hero_statement",
  "curve_annotation",
  "bar_comparison",
  "pipeline",
  "token_attention",
] as const;
export type LayoutArchetype = (typeof LAYOUT_ARCHETYPES)[number];
export const LAYOUT_DENSITIES = DENSITY_PRESET_NAMES;
export type LayoutDensity = (typeof LAYOUT_DENSITIES)[number];

const heroStatementSlots = z.object({
  kicker: z.string().optional(),
  headline: z.string().min(1),
  sub: z.string().optional(),
});

const curveAnnotationSlots = z.object({
  title: z.string().min(1),
  chart: z.object({
    points: z.array(xy).min(2),
    xMin: num,
    xMax: num,
    yMin: num,
    yMax: num,
    xLabel: z.string().optional(),
    yLabel: z.string().optional(),
    smooth: z.boolean().default(true),
    areaFill: z.boolean().default(true),
  }),
  annotation: z.object({ at: xy, text: z.string().min(1) }),
  formula: z.string().optional(),
  caption: z.string().optional(),
});

const pipelineSlots = z.object({
  title: z.string().min(1),
  steps: z.array(z.object({ label: z.string().min(1), detail: z.string().optional() })).min(2).max(6),
  note: z.string().optional(),
});

const barComparisonSlots = z.object({
  title: z.string().min(1),
  chart: z.object({
    data: z.array(num).min(1),
    labels: z.array(z.string()).optional(),
    yLabel: z.string().optional(),
  }),
  annotation: z.object({ index: z.number().int().min(0), text: z.string().min(1) }),
  formula: z.string().optional(),
  caption: z.string().optional(),
});

const tokenAttentionSlots = z.object({
  title: z.string().min(1),
  tokens: z
    .array(z.object({ text: z.string().min(1), weight: z.number().min(0).max(1).optional() }))
    .min(2)
    .max(8),
  focus: z.number().int().min(0).optional(),
  note: z.string().optional(),
});

export const layoutSchema = z.discriminatedUnion("archetype", [
  z.object({ archetype: z.literal("hero_statement"), density: z.enum(LAYOUT_DENSITIES).default("normal"), slots: heroStatementSlots }),
  z.object({ archetype: z.literal("curve_annotation"), density: z.enum(LAYOUT_DENSITIES).default("normal"), slots: curveAnnotationSlots }),
  z.object({ archetype: z.literal("bar_comparison"), density: z.enum(LAYOUT_DENSITIES).default("normal"), slots: barComparisonSlots }),
  z.object({ archetype: z.literal("pipeline"), density: z.enum(LAYOUT_DENSITIES).default("normal"), slots: pipelineSlots }),
  z.object({ archetype: z.literal("token_attention"), density: z.enum(LAYOUT_DENSITIES).default("normal"), slots: tokenAttentionSlots }),
]);

export type SceneLayout = z.output<typeof layoutSchema>;
export type SceneLayoutInput = z.input<typeof layoutSchema>;

/**
 * 原型会生成的元素 id（用于动画 target 的交叉校验）。
 * 可选槽位存在时才生成对应元素；动画 target 允许引用这些 id。
 */
export function layoutElementIds(layout: SceneLayout | undefined): string[] {
  if (!layout) return [];
  switch (layout.archetype) {
    case "hero_statement":
      return [
        "title",
        ...(layout.slots.kicker ? ["kicker"] : []),
        "headline",
        ...(layout.slots.sub ? ["rule", "sub"] : []),
      ];
    case "curve_annotation":
      return [
        "title",
        "axes",
        "curve",
        "marker",
        "annotation",
        "annotation_arrow",
        ...(layout.slots.formula ? ["formula"] : []),
        ...(layout.slots.caption ? ["caption"] : []),
      ];
    case "pipeline":
      return ["title", "flow", ...(layout.slots.note ? ["note"] : [])];
    case "bar_comparison":
      return [
        "title",
        "chart",
        "marker",
        "annotation",
        "annotation_arrow",
        ...(layout.slots.formula ? ["formula"] : []),
        ...(layout.slots.caption ? ["caption"] : []),
      ];
    case "token_attention": {
      const n = layout.slots.tokens.length;
      const focus = layout.slots.focus ?? 0;
      return [
        "title",
        ...Array.from({ length: n }, (_, i) => `token_${i + 1}`),
        "focus",
        ...Array.from({ length: n }, (_, i) => (i === focus ? [] : [`attn_${i + 1}`])).flat(),
        ...(layout.slots.note ? ["note"] : []),
      ];
    }
  }
}

// ---------------------------------------------------------------------------
// 动画（Animation）
// ---------------------------------------------------------------------------

export const EASING_TYPES = ["linear", "ease_in", "ease_out", "ease_in_out"] as const;
export type EasingType = (typeof EASING_TYPES)[number];

const animationBase = {
  /** 目标元素 id。 */
  target: z.string().min(1),
  /** 开始时间（秒）。 */
  start: num.min(0),
  /** 结束时间（秒）。 */
  end: num.positive(),
  /**
   * 词级锚点，例如 "word:梯度" 或 "word:梯度+0.3"。
   * 命中旁白词级时间戳时，把整个动画窗口平移到该词的真实语音时间；
   * start/end 仍然必填，作为动画时长与找不到锚点时的回退。
   */
  at: z.string().optional(),
  easing: z.enum(EASING_TYPES).default("ease_in_out"),
};

const textStep = z.object({
  /** 切换到该文本的时间（秒）。 */
  time: num.min(0),
  text: z.string(),
});

/** track 的一项驱动：把参数 t 写到某个元素的一个属性上（数值插值或文本模板）。 */
const trackDriven = z
  .object({
    /** 被驱动的元素 id。 */
    element: z.string().min(1),
    /** 被驱动的属性名（数值属性如 x / y / width，或文本元素的 text）。 */
    prop: z.string().min(1),
    /** 数值属性的起点（配合 to 线性插值）。 */
    from: num.optional(),
    /** 数值属性的终点。 */
    to: num.optional(),
    /** 文本模板，{t} 会被替换成当前参数值（此时元素必须是 text / formula）。 */
    format: z.string().optional(),
    /** 文本里参数值的小数位数（0~4，默认 2）。 */
    decimals: z.number().int().min(0).max(4).optional(),
  })
  .refine(
    (d) => {
      if (d.prop === "text") return d.format !== undefined;
      return d.format !== undefined || (d.from !== undefined && d.to !== undefined);
    },
    {
      message: "driven 项必须提供 format（文本）或 from 与 to（数值插值）；prop 为 text 时必须用 format",
      path: ["prop"],
    },
  );

export const animationSchema = z
  .discriminatedUnion("type", [
    z.object({ ...animationBase, type: z.literal("move"), to: xy }),
    z.object({ ...animationBase, type: z.literal("scale"), to: z.object({ scale: positive }) }),
    z.object({ ...animationBase, type: z.literal("fade_in") }),
    z.object({ ...animationBase, type: z.literal("fade_out") }),
    z.object({ ...animationBase, type: z.literal("highlight") }),
    /** 线条绘制（曲线、箭头、坐标轴、柱状图）。 */
    z.object({ ...animationBase, type: z.literal("draw") }),
    /** 文本分段变化，例如迭代过程中参数值的更新。 */
    z.object({ ...animationBase, type: z.literal("text_change"), steps: z.array(textStep).min(1) }),
    /**
     * 运动基元（PRD §5.3.8）——camera：场景级推拉摇移。target 固定填 "camera"；
     * view 是动画结束时看到的画布区域（视窗），从上一个 camera 的终点（或全景）平滑过渡。
     * 字幕层不跟随 camera（始终贴视窗相对位置）；预览与成片由同一求值保持一致。
     */
    z.object({
      ...animationBase,
      target: z.literal("camera"),
      type: z.literal("camera"),
      view: z.object({ x: num, y: num, width: positive, height: positive }),
    }),
    /**
     * 运动基元——track：一个连续参数 t（from → to）同时驱动多个元素的属性。
     * 迭代步数同时更新公式里的参数值、曲线上的点与损失高度，就用它表达。
     */
    z.object({
      ...animationBase,
      type: z.literal("track"),
      /** 参数起点。 */
      from: num,
      /** 参数终点。 */
      to: num,
      driven: z.array(trackDriven).min(1),
    }),
    /**
     * 运动基元——morph：target 元素连续变换成 toElement 的几何与内容（x / y / width / height
     * 线性插值，text 在进度中点切换）；toElement 被 target 替代，不再单独渲染。
     */
    z.object({
      ...animationBase,
      type: z.literal("morph"),
      /** 变换的目标元素 id（必须与 target 不同，两者都不能是 arrow）。 */
      toElement: z.string().min(1),
    }),
  ])
  .refine((a) => a.end > a.start, { message: "动画 end 必须大于 start", path: ["end"] })
  .refine((a) => a.at === undefined || /^word:.+/.test(a.at), {
    message: '动画锚点 at 必须形如 "word:梯度" 或 "word:梯度+0.3"',
    path: ["at"],
  });

export const ANIMATION_TYPES = [
  "move",
  "scale",
  "fade_in",
  "fade_out",
  "highlight",
  "draw",
  "text_change",
  "camera",
  "track",
  "morph",
] as const;
export type AnimationType = (typeof ANIMATION_TYPES)[number];
export type SceneAnimation = z.output<typeof animationSchema>;

// ---------------------------------------------------------------------------
// 转场（Transition）
// ---------------------------------------------------------------------------

export const TRANSITION_TYPES = ["none", "fade", "slide", "wipe"] as const;
export type TransitionType = (typeof TRANSITION_TYPES)[number];

/** 配色与动效强度的可选项来自设计令牌（tokens/design-tokens.json）。 */
export const STYLE_PALETTES = PALETTE_NAMES;
export type StylePalette = (typeof STYLE_PALETTES)[number];
export const MOTION_TYPES = MOTION_PRESET_NAMES;
export type MotionType = (typeof MOTION_TYPES)[number];

/**
 * 项目级样式预设：场景使用哪一组设计令牌。由服务端注入，LLM 不需要填写。
 * 配色在渲染时解析（元素里的令牌引用即时跟随）；字号缩放与动效强度在物化时烙入几何与动画时间。
 */
export const stylePresetSchema = z.object({
  palette: z.enum(STYLE_PALETTES).default("emerald"),
  fontScale: z.number().min(0.8).max(1.2).default(1),
  motion: z.enum(MOTION_TYPES).default("normal"),
});
export type StylePreset = z.output<typeof stylePresetSchema>;

export const transitionSchema = z.object({
  type: z.enum(TRANSITION_TYPES),
  /** 转场时长（秒）。 */
  duration: num.min(0),
});

// ---------------------------------------------------------------------------
// 场景（Scene）
// ---------------------------------------------------------------------------

export const sceneSchema = z
  .object({
    // 兼容历史场景的 1.0 / 1.1；解析后统一归一化为当前版本。
    dsl_version: z.enum(["1.0", "1.1", "1.2", "1.3", "1.4", "1.5", "1.6"]).default(DSL_VERSION).transform(() => DSL_VERSION),
    scene_id: z.string().min(1),
    title: z.string().min(1),
    /** 场景时长（秒）。 */
    duration: num.positive(),
    canvas: z.object({
      width: positive,
      height: positive,
      /** 背景色：设计令牌名或色值。默认跟随令牌 background。 */
      background: color.default("background"),
    }),
    /** 绝对坐标元素。layout 存在时可为空；两者至少要有一个。 */
    elements: z.array(elementSchema).default([]),
    /** 布局原型：LLM 只填内容，几何由渲染器计算。 */
    layout: layoutSchema.optional(),
    /** 项目级样式预设；由服务端注入，LLM 不需要填写。 */
    style: stylePresetSchema.optional(),
    animations: z.array(animationSchema).default([]),
    transition: transitionSchema.default({ type: "none", duration: 0 }),
    /** 关联的旁白/分镜 id。 */
    narration_ref: z.string().optional(),
  })
  .superRefine((scene, ctx) => {
    if (scene.elements.length === 0 && !scene.layout) {
      ctx.addIssue({ code: z.ZodIssueCode.custom, path: ["elements"], message: "场景必须至少包含一个元素或一个 layout" });
    }
    if (
      scene.layout?.archetype === "token_attention" &&
      scene.layout.slots.focus !== undefined &&
      scene.layout.slots.focus >= scene.layout.slots.tokens.length
    ) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        path: ["layout", "slots", "focus"],
        message: `focus 必须小于 tokens 数量（${scene.layout.slots.tokens.length}）`,
      });
    }
    const ids = new Set<string>();
    const layoutIds = new Set(layoutElementIds(scene.layout));
    for (const [i, el] of scene.elements.entries()) {
      if (ids.has(el.id)) {
        ctx.addIssue({ code: z.ZodIssueCode.custom, path: ["elements", i, "id"], message: `元素 id 重复："${el.id}"` });
      }
      ids.add(el.id);
      if (layoutIds.has(el.id)) {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          path: ["elements", i, "id"],
          message: `元素 id "${el.id}" 与 layout 生成的元素冲突`,
        });
      }
      if (el.type === "video" && !el.props.src && !el.props.manim) {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          path: ["elements", i, "props", "src"],
          message: "video 元素必须有 src（media://key 或绝对 URL），或用 manim 指定要渲染的模板",
        });
      }
      if (el.type === "flowchart") {
        const nodeIds = new Set(el.props.nodes.map((n) => n.id));
        for (const [j, edge] of el.props.edges.entries()) {
          for (const end of [edge.from, edge.to]) {
            if (!nodeIds.has(end)) {
              ctx.addIssue({
                code: z.ZodIssueCode.custom,
                path: ["elements", i, "props", "edges", j, end === edge.from ? "from" : "to"],
                message: `流程图边引用了不存在的节点 "${end}"`,
              });
            }
          }
        }
      }
      if (el.type === "code") {
        const lineCount = el.props.code.split("\n").length;
        const line = el.props.line ?? 0;
        if (line > lineCount) {
          ctx.addIssue({
            code: z.ZodIssueCode.custom,
            path: ["elements", i, "props", "line"],
            message: `code 的 line（${line}）超出了代码行数（${lineCount} 行）`,
          });
        }
      }
      if (el.type === "feature_map") {
        const { values, focus } = el.props;
        const width = values[0]?.length ?? 0;
        for (const [r, row] of values.entries()) {
          if (row.length !== width) {
            ctx.addIssue({
              code: z.ZodIssueCode.custom,
              path: ["elements", i, "props", "values", r],
              message: `feature_map 每行长度必须一致（第 0 行 ${width} 列，第 ${r} 行 ${row.length} 列）`,
            });
          }
        }
        if (focus && (focus.row + focus.rows > values.length || focus.col + focus.cols > width)) {
          ctx.addIssue({
            code: z.ZodIssueCode.custom,
            path: ["elements", i, "props", "focus"],
            message: `feature_map 的 focus 窗口超出了网格（${values.length} 行 × ${width} 列）`,
          });
        }
      }
    }
    for (const [i, anim] of scene.animations.entries()) {
      // camera 是场景级基元，target 固定 "camera"，不指向元素。
      if (anim.type === "camera") {
        if (anim.target !== "camera") {
          ctx.addIssue({
            code: z.ZodIssueCode.custom,
            path: ["animations", i, "target"],
            message: 'camera 动画的 target 必须是 "camera"',
          });
        }
      } else if (!ids.has(anim.target) && !layoutIds.has(anim.target)) {
        ctx.addIssue({ code: z.ZodIssueCode.custom, path: ["animations", i, "target"], message: `动画目标 "${anim.target}" 不存在` });
      }
      if (anim.end > scene.duration) {
        ctx.addIssue({ code: z.ZodIssueCode.custom, path: ["animations", i, "end"], message: `动画结束时间 ${anim.end}s 超出场景时长 ${scene.duration}s` });
      }
      if (anim.type === "text_change") {
        const target = scene.elements.find((el) => el.id === anim.target);
        if (target && target.type !== "text" && target.type !== "formula") {
          ctx.addIssue({ code: z.ZodIssueCode.custom, path: ["animations", i, "target"], message: "text_change 只能作用于 text / formula 元素" });
        }
      }
      if (anim.type === "track") {
        for (const [j, driven] of anim.driven.entries()) {
          const drivenEl = scene.elements.find((el) => el.id === driven.element);
          const known = drivenEl || layoutIds.has(driven.element);
          if (!known) {
            ctx.addIssue({
              code: z.ZodIssueCode.custom,
              path: ["animations", i, "driven", j, "element"],
              message: `track 驱动的元素 "${driven.element}" 不存在`,
            });
          } else if (driven.format !== undefined && drivenEl && drivenEl.type !== "text" && drivenEl.type !== "formula") {
            ctx.addIssue({
              code: z.ZodIssueCode.custom,
              path: ["animations", i, "driven", j, "format"],
              message: "track 的 format 文本只能驱动 text / formula 元素",
            });
          } else if (drivenEl?.type === "arrow" && (driven.from !== undefined || driven.to !== undefined)) {
            ctx.addIssue({
              code: z.ZodIssueCode.custom,
              path: ["animations", i, "driven", j, "element"],
              message: "track 不能驱动 arrow（它没有 x / y / width / height 属性）",
            });
          }
        }
      }
      if (anim.type === "morph") {
        const from = scene.elements.find((el) => el.id === anim.target);
        const to = scene.elements.find((el) => el.id === anim.toElement);
        if (!to && !layoutIds.has(anim.toElement)) {
          ctx.addIssue({
            code: z.ZodIssueCode.custom,
            path: ["animations", i, "toElement"],
            message: `morph 的目标元素 "${anim.toElement}" 不存在`,
          });
        }
        if (from?.type === "arrow" || to?.type === "arrow") {
          ctx.addIssue({
            code: z.ZodIssueCode.custom,
            path: ["animations", i, "toElement"],
            message: "morph 不能作用于 arrow（它没有包围盒几何）",
          });
        }
        if (anim.toElement === anim.target) {
          ctx.addIssue({
            code: z.ZodIssueCode.custom,
            path: ["animations", i, "toElement"],
            message: "morph 的 toElement 不能与 target 相同",
          });
        }
      }
    }
  });

export type Scene = z.output<typeof sceneSchema>;
/** LLM 产出（或用户编辑）的原始输入，允许省略有默认值的字段。 */
export type SceneInput = z.input<typeof sceneSchema>;

// ---------------------------------------------------------------------------
// 校验入口
// ---------------------------------------------------------------------------

export interface SceneIssue {
  /** 字段路径，例如 `elements[0].props.width`。 */
  path: string;
  message: string;
}

export type SceneParseResult = { success: true; data: Scene } | { success: false; issues: SceneIssue[] };

const formatPath = (path: PropertyKey[]): string => {
  if (path.length === 0) return "(root)";
  return path.reduce<string>((acc, seg) => {
    const key = String(seg);
    return typeof seg === "number" ? `${acc}[${key}]` : acc ? `${acc}.${key}` : key;
  }, "");
};

/** 校验并解析 Scene DSL。失败时返回可直接反馈给 LLM/用户的具体字段错误。 */
export function parseScene(input: unknown): SceneParseResult {
  const result = sceneSchema.safeParse(input);
  if (result.success) return { success: true, data: result.data };
  return {
    success: false,
    issues: result.error.issues.map((issue) => ({ path: formatPath(issue.path), message: issue.message })),
  };
}
