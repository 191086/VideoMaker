import type {
  ElementProps,
  LayoutDensity,
  MotionType,
  Scene,
  SceneAnimation,
  SceneElement,
  SceneLayout,
  TypeTokenName,
} from "@videomaker/scene-dsl";
import { layoutElementIds } from "@videomaker/scene-dsl";
import { measureTextWidth, rectBorderPoint, splitLines } from "./draw";
import { fitTitle } from "./text-metrics";
import { latexPlainText, resolveFormulaFormat } from "./formula";
import { resolveTokens } from "./theme";
import { resolveSceneTokens, type DesignTokens } from "./tokens";

/**
 * 布局原型引擎。
 *
 * LLM 只负责选择 archetype 并填写内容槽位；这里把槽位展开为带确定几何的元素。
 * 坐标、字号、间距、注释落点全部由代码计算，模型物理上做不出「标签压在曲线上」。
 * 颜色与字号一律写成设计令牌名：配色在渲染时跟随场景的样式预设，
 * 不再在物化时把色值烙进元素。绝对坐标 elements 仍然保留为 escape hatch。
 *
 * 与 apps/api/app/services/layouts.py 保持等价：服务端在 LLM 输出进入系统时物化
 * （并做布局 lint），客户端在渲染 layout-only 场景时展开。两侧的几何必须一致。
 */

const clamp = (value: number, min: number, max: number) => Math.min(max, Math.max(min, value));

const round2 = (value: number) => Math.round(value * 100) / 100;

export interface LayoutExpansion {
  elements: SceneElement[];
  animations: SceneAnimation[];
}

type DurationToken = keyof DesignTokens["duration"];

/** 默认动画的时长一律取自动效令牌；开始时间是编排时间轴，按内容节奏手写。 */
const fade = (tokens: DesignTokens, target: string, start: number, duration: DurationToken): SceneAnimation => ({
  type: "fade_in",
  target,
  start,
  end: round2(start + tokens.duration[duration]),
  easing: tokens.easing.enter,
});
const draw = (tokens: DesignTokens, target: string, start: number, duration: DurationToken): SceneAnimation => ({
  type: "draw",
  target,
  start,
  end: round2(start + tokens.duration[duration]),
  easing: tokens.easing.standard,
});

/**
 * 信息密度目前作用于文本 / 公式字号，容器几何保持稳定。
 * 默认密度与字号缩放下保留字阶令牌名（渲染时解析，跟随项目预设）；否则物化为具体像素。
 */
function applyDensity(elements: SceneElement[], density: LayoutDensity, tokens: DesignTokens): SceneElement[] {
  const scale = tokens.density[density] * tokens.fontScale;
  if (scale === 1) return elements;
  return elements.map((element) => {
    if ((element.type !== "text" && element.type !== "formula") || element.props.fontSize === undefined) return element;
    const size = element.props.fontSize;
    const base = typeof size === "string" ? tokens.typeBase[size] : size;
    return { ...element, props: { ...element.props, fontSize: Math.round(base * scale) } } as SceneElement;
  });
}

/** 动效强度：缩放原型默认动画的时间窗口。 */
function applyMotion(animations: SceneAnimation[], tokens: DesignTokens, motion: MotionType | undefined): SceneAnimation[] {
  const scale = tokens.motion[motion ?? "normal"];
  if (scale === 1) return animations;
  return animations.map((animation) => ({ ...animation, start: round2(animation.start * scale), end: round2(animation.end * scale) }));
}

const text = (id: string, props: ElementProps<"text">): SceneElement => ({ id, type: "text", props });
const formula = (id: string, props: ElementProps<"formula">): SceneElement => ({ id, type: "formula", props });
const shape = (id: string, props: ElementProps<"shape">): SceneElement => ({ id, type: "shape", props });
const arrow = (id: string, props: ElementProps<"arrow">): SceneElement => ({ id, type: "arrow", props });
const axes = (id: string, props: ElementProps<"coordinate_system">): SceneElement => ({ id, type: "coordinate_system", props });
const curve = (id: string, props: ElementProps<"function_curve">): SceneElement => ({ id, type: "function_curve", props });
const flow = (id: string, props: ElementProps<"flowchart">): SceneElement => ({ id, type: "flowchart", props });
const barChart = (id: string, props: ElementProps<"bar_chart">): SceneElement => ({ id, type: "bar_chart", props });

/** 关键点标记的边长：曲线与柱状图注释共用。 */
const MARKER = 24;

/**
 * 镜头标题。hero_statement 没有标题槽位，用场景标题；
 * 其余原型的标题来自 slots.title（LLM 为该画面选的标题）。
 */
function titleElement(textValue: string, tokens: DesignTokens): SceneElement {
  const fit = fitTitle(textValue, tokens);
  const zone = tokens.zones.title;
  return text("title", {
    x: zone.x,
    // 在标题区内垂直居中：单行时仍是 y=220、高 90。
    y: round2(zone.y + (zone.height - fit.height) / 2),
    width: zone.width,
    height: fit.height,
    text: fit.text,
    fontSize: fit.fontSize,
    fontWeight: tokens.weight.strong,
    align: "center",
    valign: "middle",
    color: "text",
  });
}

// ---------------------------------------------------------------------------
// hero_statement
// ---------------------------------------------------------------------------

function heroStatement(scene: Scene, layout: Extract<SceneLayout, { archetype: "hero_statement" }>, tokens: DesignTokens): LayoutExpansion {
  const { kicker, headline, sub } = layout.slots;
  const hero = tokens.layouts.hero;
  const elements: SceneElement[] = [titleElement(scene.title, tokens)];

  if (kicker) {
    elements.push(
      text("kicker", {
        x: tokens.zones.body.x,
        y: hero.kicker.y,
        width: tokens.zones.body.width,
        height: hero.kicker.height,
        text: kicker,
        fontSize: "label",
        fontWeight: tokens.weight.medium,
        align: "center",
        valign: "middle",
        color: "muted",
      }),
    );
  }

  const headlineSize: TypeTokenName = headline.length > 48 ? "title" : headline.length > 28 ? "headline" : "display";
  elements.push(
    text("headline", {
      x: tokens.zones.body.x,
      y: hero.headline.y,
      width: tokens.zones.body.width,
      height: hero.headline.height,
      text: headline,
      fontSize: headlineSize,
      fontWeight: tokens.weight.strong,
      align: "center",
      valign: "middle",
      color: "text",
    }),
  );

  if (sub) {
    elements.push(
      shape("rule", {
        x: tokens.canvas.width / 2 - hero.rule.width / 2,
        y: hero.rule.y,
        width: hero.rule.width,
        height: hero.rule.height,
        shape: "rect",
        fill: "accent",
        radius: tokens.radius.rule,
      }),
      text("sub", {
        x: hero.sub.x,
        y: hero.sub.y,
        width: hero.sub.width,
        height: hero.sub.height,
        text: sub,
        fontSize: "subtitle",
        align: "center",
        valign: "top",
        color: "muted",
      }),
    );
  }

  const animations: SceneAnimation[] = [fade(tokens, "title", 0, "short")];
  if (kicker) animations.push(fade(tokens, "kicker", 0.1, "short"));
  animations.push(fade(tokens, "headline", 0.15, "medium"));
  if (sub) {
    animations.push(fade(tokens, "rule", 0.65, "micro"));
    animations.push(fade(tokens, "sub", 0.85, "medium"));
  }
  return { elements, animations };
}

// ---------------------------------------------------------------------------
// curve_annotation
// ---------------------------------------------------------------------------

function curveAnnotation(
  layout: Extract<SceneLayout, { archetype: "curve_annotation" }>,
  tokens: DesignTokens,
): LayoutExpansion {
  const { title, chart, annotation, formula: formulaText, caption } = layout.slots;
  const elements: SceneElement[] = [titleElement(title, tokens)];

  const box = tokens.layouts.chart;
  const rangeProps = {
    xMin: chart.xMin,
    xMax: chart.xMax,
    yMin: chart.yMin,
    yMax: chart.yMax,
    xLabel: chart.xLabel,
    yLabel: chart.yLabel,
  };
  elements.push(
    axes("axes", { ...box, ...rangeProps, ticks: 8, stroke: "border", color: "muted" }),
    curve("curve", { ...box, ...rangeProps, points: chart.points, smooth: chart.smooth, areaFill: chart.areaFill, stroke: "accent", strokeWidth: tokens.stroke.heavy }),
  );

  // 数据坐标 → 画布坐标。
  const xSpan = Math.max(1e-6, chart.xMax - chart.xMin);
  const ySpan = Math.max(1e-6, chart.yMax - chart.yMin);
  const px = box.x + ((annotation.at.x - chart.xMin) / xSpan) * box.width;
  const py = box.y + ((chart.yMax - annotation.at.y) / ySpan) * box.height;
  const markerX = clamp(px - MARKER / 2, box.x, box.x + box.width - MARKER);
  const markerY = clamp(py - MARKER / 2, box.y, box.y + box.height - MARKER);
  elements.push(
    shape("marker", {
      x: markerX,
      y: markerY,
      width: MARKER,
      height: MARKER,
      shape: "circle",
      fill: "warm",
      stroke: "warmLight",
      strokeWidth: tokens.stroke.medium,
    }),
  );

  // 注释卡片优先放在数据点上方；空间不足时放到下方。
  const { width: annW, height: annH } = tokens.layouts.annotation;
  let ax = clamp(px - annW / 2, tokens.safeArea.left, tokens.canvas.width - tokens.safeArea.right - annW);
  let ay = py - annH - tokens.space.calloutLead;
  const above = ay >= box.y + tokens.space.calloutClear;
  if (!above) ay = py + tokens.space.calloutDrop;
  ay = clamp(ay, box.y, box.y + box.height - annH);
  elements.push(
    text("annotation", {
      x: ax,
      y: ay,
      width: annW,
      height: annH,
      text: annotation.text,
      fontSize: "callout",
      align: "center",
      valign: "middle",
      color: "dangerLight",
      fill: "inset",
      stroke: "danger",
      strokeWidth: tokens.stroke.thin,
      radius: tokens.radius.card,
    }),
  );
  elements.push(
    arrow("annotation_arrow", {
      x: ax + annW / 2,
      y: above ? ay + annH : ay,
      x1: ax + annW / 2,
      y1: above ? ay + annH : ay,
      x2: markerX + MARKER / 2,
      y2: markerY + MARKER / 2,
      stroke: "danger",
      strokeWidth: tokens.stroke.medium,
      head: "end",
    }),
  );

  if (formulaText) {
    elements.push(
      formula("formula", {
        ...tokens.layouts.formula,
        text: formulaText,
        fontSize: "formula",
        align: "center",
        valign: "middle",
      }),
    );
  }
  if (caption) {
    elements.push(
      text("caption", {
        ...tokens.layouts.caption,
        text: caption,
        fontSize: "body",
        align: "center",
        valign: "middle",
        color: "muted",
      }),
    );
  }

  const animations: SceneAnimation[] = [
    fade(tokens, "title", 0, "short"),
    draw(tokens, "axes", 0.3, "medium"),
    draw(tokens, "curve", 0.8, "long"),
    fade(tokens, "marker", 2.4, "short"),
    fade(tokens, "annotation", 2.8, "medium"),
    draw(tokens, "annotation_arrow", 3.2, "short"),
  ];
  if (formulaText) animations.push(fade(tokens, "formula", 1.4, "medium"));
  if (caption) animations.push(fade(tokens, "caption", 3.4, "medium"));
  return { elements, animations };
}

// ---------------------------------------------------------------------------
// bar_comparison
// ---------------------------------------------------------------------------

function barComparison(
  layout: Extract<SceneLayout, { archetype: "bar_comparison" }>,
  tokens: DesignTokens,
): LayoutExpansion {
  const { title, chart, annotation, formula: formulaText, caption } = layout.slots;
  const elements: SceneElement[] = [titleElement(title, tokens)];

  const box = tokens.layouts.chart;
  const n = chart.data.length;
  const maxAbs = Math.max(...chart.data.map(Math.abs), 1);
  const yMax = maxAbs * 1.15;
  elements.push(barChart("chart", { ...box, data: chart.data, labels: chart.labels, yMax, fill: "blue", stroke: "none" }));

  // 与 BarChart 组件的内部布局保持一致，计算被注释柱子的顶部。
  const labelFont = Math.max(tokens.type.tick, Math.min(tokens.type.caption, Math.round((box.width / n) * 0.22)));
  const bottomPad = chart.labels ? labelFont * 1.9 : labelFont * 0.6;
  const baseline = box.y + box.height - bottomPad;
  const plotH = box.height - bottomPad;
  const slot = box.width / n;
  const index = clamp(annotation.index, 0, n - 1);
  const barH = (Math.max(chart.data[index], 0) / yMax) * plotH;
  const barCx = box.x + index * slot + slot / 2;
  const barTop = baseline - barH;
  const markerX = clamp(barCx - MARKER / 2, box.x, box.x + box.width - MARKER);
  const markerY = clamp(barTop - MARKER / 2, box.y, box.y + box.height - MARKER);
  elements.push(
    shape("marker", {
      x: markerX,
      y: markerY,
      width: MARKER,
      height: MARKER,
      shape: "circle",
      fill: "warm",
      stroke: "warmLight",
      strokeWidth: tokens.stroke.medium,
    }),
  );

  const { width: annW, height: annH } = tokens.layouts.annotation;
  const ax = clamp(barCx - annW / 2, tokens.safeArea.left, tokens.canvas.width - tokens.safeArea.right - annW);
  let ay = barTop - annH - tokens.space.calloutGap;
  const above = ay >= box.y + tokens.space.calloutClear;
  if (!above) ay = barTop + tokens.space.calloutGap;
  ay = clamp(ay, box.y, box.y + box.height - annH);
  elements.push(
    text("annotation", {
      x: ax,
      y: ay,
      width: annW,
      height: annH,
      text: annotation.text,
      fontSize: "callout",
      align: "center",
      valign: "middle",
      color: "dangerLight",
      fill: "inset",
      stroke: "danger",
      strokeWidth: tokens.stroke.thin,
      radius: tokens.radius.card,
    }),
  );
  elements.push(
    arrow("annotation_arrow", {
      x: ax + annW / 2,
      y: above ? ay + annH : ay,
      x1: ax + annW / 2,
      y1: above ? ay + annH : ay,
      x2: markerX + MARKER / 2,
      y2: markerY + MARKER / 2,
      stroke: "danger",
      strokeWidth: tokens.stroke.medium,
      head: "end",
    }),
  );

  if (formulaText) {
    elements.push(
      formula("formula", {
        ...tokens.layouts.formula,
        text: formulaText,
        fontSize: "formula",
        align: "center",
        valign: "middle",
      }),
    );
  }
  if (caption) {
    elements.push(
      text("caption", {
        ...tokens.layouts.caption,
        text: caption,
        fontSize: "body",
        align: "center",
        valign: "middle",
        color: "muted",
      }),
    );
  }

  const animations: SceneAnimation[] = [
    fade(tokens, "title", 0, "short"),
    draw(tokens, "chart", 0.4, "long"),
    fade(tokens, "marker", 2.0, "short"),
    fade(tokens, "annotation", 2.4, "medium"),
    draw(tokens, "annotation_arrow", 2.8, "short"),
  ];
  if (formulaText) animations.push(fade(tokens, "formula", 1.6, "medium"));
  if (caption) animations.push(fade(tokens, "caption", 3.2, "medium"));
  return { elements, animations };
}

// ---------------------------------------------------------------------------
// pipeline
// ---------------------------------------------------------------------------

function pipeline(layout: Extract<SceneLayout, { archetype: "pipeline" }>, tokens: DesignTokens): LayoutExpansion {
  const { title, steps, note } = layout.slots;
  const elements: SceneElement[] = [titleElement(title, tokens)];

  const spec = tokens.layouts.pipeline;
  const box = spec.box;
  const n = steps.length;
  const horizontal = spec.direction === "right";
  // 竖屏的节点给出 x 与宽度，横屏的给出最大宽度与高度。
  const nodeSpec = spec.node as { x?: number; width?: number; height?: number };
  const gap = n <= 4 ? tokens.space.nodeGap : tokens.space.nodeGapDense;
  // 竖向（竖屏）：节点自上而下叠放，放不下就压低高度；横向（横屏）：从左到右排开，宽度按剩余空间均分。
  let nodes;
  if (horizontal) {
    const nodeW = Math.min(nodeSpec.width ?? 0, Math.floor((box.width - (n - 1) * gap) / n));
    const nodeH = nodeSpec.height ?? 0;
    const startX = Math.max(0, (box.width - (n * nodeW + (n - 1) * gap)) / 2);
    const startY = Math.max(0, (box.height - nodeH) / 2);
    nodes = steps.map((step, i) => ({
      id: `step_${i + 1}`,
      label: step.detail ? `${step.label}\n${step.detail}` : step.label,
      x: startX + i * (nodeW + gap),
      y: startY,
      width: nodeW,
      height: nodeH,
    }));
  } else {
    let nodeH = n <= 4 ? 120 : 110;
    let total = n * nodeH + (n - 1) * gap;
    if (total > box.height) {
      nodeH = Math.max(78, Math.floor((box.height - (n - 1) * gap) / n));
      total = n * nodeH + (n - 1) * gap;
    }
    const startY = Math.max(0, (box.height - total) / 2);
    nodes = steps.map((step, i) => ({
      id: `step_${i + 1}`,
      label: step.detail ? `${step.label}\n${step.detail}` : step.label,
      x: nodeSpec.x ?? 0,
      y: startY + i * (nodeH + gap),
      width: nodeSpec.width ?? 0,
      height: nodeH,
    }));
  }
  elements.push(
    flow("flow", {
      ...box,
      nodes,
      edges: steps.slice(1).map((_, i) => ({ from: `step_${i + 1}`, to: `step_${i + 2}` })),
      direction: spec.direction === "right" ? "right" : "down",
      stroke: "blue",
      strokeWidth: tokens.stroke.medium,
      color: "muted",
    }),
  );

  if (note) {
    elements.push(
      text("note", {
        x: tokens.zones.body.x,
        y: spec.note.y,
        width: tokens.zones.body.width,
        height: spec.note.height,
        text: note,
        fontSize: "body",
        align: "center",
        valign: "middle",
        color: "muted",
      }),
    );
  }

  const animations: SceneAnimation[] = [fade(tokens, "title", 0, "short"), draw(tokens, "flow", 0.4, "extended")];
  if (note) animations.push(fade(tokens, "note", 3.0, "medium"));
  return { elements, animations };
}

// ---------------------------------------------------------------------------
// token_attention
// ---------------------------------------------------------------------------

function tokenAttention(
  layout: Extract<SceneLayout, { archetype: "token_attention" }>,
  tokens: DesignTokens,
): LayoutExpansion {
  const { title, tokens: items, focus, note } = layout.slots;
  const elements: SceneElement[] = [titleElement(title, tokens)];

  const spec = tokens.layouts.tokens;
  const box = spec.box;
  const n = items.length;
  // 每行放几列随画幅走（竖屏最多 4 列，横屏一行排开）。
  const cols = spec.columns[Math.min(n, spec.columns.length) - 1];
  const rows = Math.ceil(n / cols);
  const gapX = tokens.space.md;
  const gapY = tokens.space.chipGapY;
  const pad = tokens.space.focusPad;
  // chip 超出轨道宽度时按剩余空间收窄；焦点描边比 chip 外扩 focusPad，整排（含描边）也要落在安全区内。
  const boxCenter = box.x + box.width / 2;
  const room = Math.min(
    box.width,
    2 *
      Math.min(
        boxCenter - pad - tokens.safeArea.left,
        tokens.canvas.width - tokens.safeArea.right - pad - boxCenter,
      ),
  );
  const chipW = Math.min(
    cols <= 3 ? spec.chipWidth : spec.denseChipWidth,
    Math.floor((room - (cols - 1) * gapX) / cols),
  );
  const chipH = spec.chipHeight;
  const gridW = cols * chipW + (cols - 1) * gapX;
  const gridH = rows * chipH + (rows - 1) * gapY;
  const startX = box.x + (box.width - gridW) / 2;
  const startY = box.y + (box.height - gridH) / 2;
  const chipAt = (index: number) => {
    const row = Math.floor(index / cols);
    const col = index % cols;
    return {
      x: startX + col * (chipW + gapX),
      y: startY + row * (chipH + gapY),
      width: chipW,
      height: chipH,
    };
  };
  const focusIndex = clamp(focus ?? 0, 0, n - 1);
  const focusChip = chipAt(focusIndex);
  const focusCx = focusChip.x + chipW / 2;
  const focusCy = focusChip.y + chipH / 2;

  // 注意力弧线画在 chip 下面，避免穿过文字。
  items.forEach((item, i) => {
    if (i === focusIndex) return;
    const chip = chipAt(i);
    const weight = item.weight ?? 0.35;
    const targetCx = chip.x + chip.width / 2;
    const targetCy = chip.y + chip.height / 2;
    const [sx, sy] = rectBorderPoint(focusCx, focusCy, chipW, chipH, targetCx, targetCy);
    const [ex, ey] = rectBorderPoint(targetCx, targetCy, chip.width, chip.height, focusCx, focusCy);
    elements.push(
      arrow(`attn_${i + 1}`, {
        x: sx,
        y: sy,
        x1: sx,
        y1: sy,
        x2: ex,
        y2: ey,
        stroke: "blue",
        strokeWidth: tokens.stroke.thin + weight * tokens.stroke.thick,
        opacity: 0.3 + weight * 0.5,
        head: "end",
      }),
    );
  });

  items.forEach((item, i) => {
    const chip = chipAt(i);
    const isFocus = i === focusIndex;
    elements.push(
      flow(`token_${i + 1}`, {
        ...chip,
        nodes: [{ id: "chip", label: item.text, x: 0, y: 0, width: chip.width, height: chip.height }],
        edges: [],
        direction: "right",
        stroke: isFocus ? "warm" : "blue",
        strokeWidth: isFocus ? tokens.stroke.thick : tokens.stroke.thin,
        fill: isFocus ? "warmTint" : "panel",
      }),
    );
  });

  elements.push(
    shape("focus", {
      x: focusChip.x - pad,
      y: focusChip.y - pad,
      width: chipW + pad * 2,
      height: chipH + pad * 2,
      shape: "rect",
      fill: "none",
      stroke: "warm",
      strokeWidth: tokens.stroke.thick,
      radius: tokens.radius.focus,
    }),
  );

  if (note) {
    elements.push(
      text("note", {
        x: tokens.zones.body.x,
        y: spec.note.y,
        width: tokens.zones.body.width,
        height: spec.note.height,
        text: note,
        fontSize: "body",
        align: "center",
        valign: "middle",
        color: "muted",
      }),
    );
  }

  const animations: SceneAnimation[] = [fade(tokens, "title", 0, "short")];
  items.forEach((_, i) => animations.push(draw(tokens, `token_${i + 1}`, round2(0.4 + i * tokens.stagger), "short")));
  items.forEach((_, i) => {
    if (i !== focusIndex) animations.push(draw(tokens, `attn_${i + 1}`, round2(1.5 + i * tokens.stagger), "medium"));
  });
  animations.push(fade(tokens, "focus", 1.4, "short"));
  if (note) animations.push(fade(tokens, "note", 2.6, "medium"));
  return { elements, animations };
}

/** 展开 layout：返回原型生成的元素与默认动画。 */
export function expandLayout(scene: Scene, layout: SceneLayout): LayoutExpansion {
  const tokens = resolveTokens(scene.style, scene.canvas);
  const expansion = (() => {
    switch (layout.archetype) {
      case "hero_statement":
        return heroStatement(scene, layout, tokens);
      case "curve_annotation":
        return curveAnnotation(layout, tokens);
      case "bar_comparison":
        return barComparison(layout, tokens);
      case "pipeline":
        return pipeline(layout, tokens);
      case "token_attention":
        return tokenAttention(layout, tokens);
    }
  })();
  return {
    elements: applyDensity(expansion.elements, layout.density ?? "normal", tokens),
    animations: applyMotion(expansion.animations, tokens, scene.style?.motion),
  };
}

// ---------------------------------------------------------------------------
// 安全区钳制与渲染前归一化
// ---------------------------------------------------------------------------

/**
 * 把越界元素推回主体安全区。
 * - 盒状元素：钳制 x/y，宽度/高度超过安全区时收缩；
 * - arrow：两个端点一起钳制，避免箭头飞出画面。
 */
export function clampToSafeArea(scene: Scene): Scene {
  // 安全区随画幅走：按场景自己的画布取。
  const { safeArea, canvas } = resolveTokens(undefined, scene.canvas);
  const left = safeArea.left;
  const top = safeArea.top;
  const right = canvas.width - safeArea.right;
  const bottom = safeArea.bottom;
  const maxW = right - left;
  const maxH = bottom - top;

  return {
    ...scene,
    elements: scene.elements.map((element) => {
      if (element.type === "arrow") {
        const x1 = clamp(element.props.x1, left, right);
        const y1 = clamp(element.props.y1, top, bottom);
        const x2 = clamp(element.props.x2, left, right);
        const y2 = clamp(element.props.y2, top, bottom);
        if (x1 === element.props.x1 && y1 === element.props.y1 && x2 === element.props.x2 && y2 === element.props.y2) {
          return element;
        }
        return { ...element, props: { ...element.props, x: x1, y: y1, x1, y1, x2, y2 } } as SceneElement;
      }
      const { x, y, width, height } = element.props;
      const w = Math.min(width, maxW);
      const h = Math.min(height, maxH);
      const nx = clamp(x, left, right - w);
      const ny = clamp(y, top, bottom - h);
      if (nx === x && ny === y && w === width && h === height) return element;
      return { ...element, props: { ...element.props, x: nx, y: ny, width: w, height: h } } as SceneElement;
    }),
  };
}

/**
 * 渲染前把 layout 展开为元素，并做安全区钳制。
 * - 服务端已经物化的场景（elements 非空且包含全部 layout id）直接复用，避免重复展开；
 * - 仅 layout 的场景在客户端展开；
 * - 没有任何动画时使用原型自带的默认动画。
 */
export function resolveSceneForRender(scene: Scene): Scene {
  const layoutIds = layoutElementIds(scene.layout);
  const materialized =
    layoutIds.length > 0 && layoutIds.every((id) => scene.elements.some((element) => element.id === id));
  if (!scene.layout || materialized) return clampToSafeArea(scene);

  const expansion = expandLayout(scene, scene.layout);
  let animations = scene.animations.length > 0 ? scene.animations : expansion.animations;
  if (scene.animations.length === 0 && animations.length > 0) {
    const maxEnd = Math.max(...animations.map((animation) => animation.end));
    if (maxEnd > scene.duration && maxEnd > 0) {
      const factor = Math.max(0.2, scene.duration / maxEnd);
      animations = animations.map((animation) => ({
        ...animation,
        start: round2(animation.start * factor),
        end: round2(animation.end * factor),
      }));
    }
  }
  const merged: Scene = {
    ...scene,
    elements: [...expansion.elements, ...scene.elements],
    animations,
    layout: undefined,
  };
  return clampToSafeArea(merged);
}

// ---------------------------------------------------------------------------
// 布局 lint（TS 侧，供编辑器即时提示；Python 侧有等价实现用于 LLM 修复回路）
// ---------------------------------------------------------------------------

export interface LayoutIssue {
  path: string;
  message: string;
}

const EXEMPT_OVERLAP = new Set(["arrow", "function_curve", "coordinate_system", "flowchart", "bar_chart", "line_chart"]);
const TEXT_TYPES = new Set(["text", "formula"]);
const CONTAINER_TYPES = new Set(["shape", "bounding_box", "image", "video", "bar_chart", "line_chart", "matrix", "feature_map", "code", "iou_demo"]);

function elementBox(element: SceneElement): { x: number; y: number; width: number; height: number } {
  if (element.type === "arrow") {
    return {
      x: Math.min(element.props.x1, element.props.x2),
      y: Math.min(element.props.y1, element.props.y2),
      width: Math.abs(element.props.x2 - element.props.x1),
      height: Math.abs(element.props.y2 - element.props.y1),
    };
  }
  const { x, y, width, height } = element.props;
  return { x, y, width, height };
}

function intersectionArea(
  a: { x: number; y: number; width: number; height: number },
  b: { x: number; y: number; width: number; height: number },
): number {
  const w = Math.max(0, Math.min(a.x + a.width, b.x + b.width) - Math.max(a.x, b.x));
  const h = Math.max(0, Math.min(a.y + a.height, b.y + b.height) - Math.max(a.y, b.y));
  return w * h;
}

function inside(inner: { x: number; y: number; width: number; height: number }, outer: { x: number; y: number; width: number; height: number }): boolean {
  return inner.x >= outer.x - 2 && inner.y >= outer.y - 2 && inner.x + inner.width <= outer.x + outer.width + 2 && inner.y + inner.height <= outer.y + outer.height + 2;
}

/** 检查元素包围盒越界、重叠、文本溢出与字号。字号令牌先按场景预设解析成像素再判断。 */
export function validateLayout(scene: Scene): LayoutIssue[] {
  const issues: LayoutIssue[] = [];
  const tokens = resolveTokens(scene.style, scene.canvas);
  const resolved = resolveSceneTokens(scene, tokens);
  const left = tokens.safeArea.left;
  const top = tokens.safeArea.top;
  const right = tokens.canvas.width - tokens.safeArea.right;
  const bottom = tokens.safeArea.bottom;

  resolved.elements.forEach((element, index) => {
    const box = elementBox(element);
    if (box.x < left - 1 || box.y < top - 1 || box.x + box.width > right + 1 || box.y + box.height > bottom + 1) {
      issues.push({
        path: `elements[${index}].props`,
        message: `元素 "${element.id}" 越出安全区（x ${Math.round(box.x)}~${Math.round(box.x + box.width)}，y ${Math.round(box.y)}~${Math.round(box.y + box.height)}）`,
      });
    }

    if (element.type === "text" || element.type === "formula") {
      const fontSize = element.props.fontSize ?? (element.type === "text" ? tokens.type.subtitle : tokens.type.title);
      // 最小可读字号取未缩放的基础字阶：项目的字号缩放不能把下限一起压低。
      if (fontSize < tokens.typeBase.tick) {
        issues.push({ path: `elements[${index}].props.fontSize`, message: `元素 "${element.id}" 字号 ${fontSize}px 低于最小可读字号 ${tokens.typeBase.tick}px` });
      }
      const text = element.props.text ?? "";
      const fontFamily = element.type === "formula" ? tokens.font.math : tokens.font.sans;
      // LaTeX 公式按去掉排版记号后的可见文本估算宽度；渲染端会按真实排版宽度自动缩放。
      const lintText = element.type === "formula" && resolveFormulaFormat(element.props) === "latex" ? latexPlainText(text) : text;
      const longestLine = Math.max(
        ...lintText.split("\n").map((line) => measureTextWidth(line, fontSize, element.props.fontWeight ?? "normal", fontFamily)),
        0,
      );
      if (element.type === "formula" && longestLine > element.props.width * 1.1) {
        issues.push({
          path: `elements[${index}].props.text`,
          message: `公式 "${element.id}" 实测宽度约 ${Math.round(longestLine)}px，超过容器 ${Math.round(element.props.width)}px`,
        });
      }
      if (element.type === "text") {
        const lines = splitLines(text, element.props.width, fontSize, element.props.fontWeight ?? "normal", fontFamily);
        const required = lines.length * fontSize * tokens.lineHeight.normal;
        if (required > element.props.height * 1.25) {
          issues.push({
            path: `elements[${index}].props.height`,
            message: `文本 "${element.id}" 预计需要 ${Math.round(required)}px 高度，超过容器 ${Math.round(element.props.height)}px`,
          });
        }
      }
    }
  });

  for (let i = 0; i < resolved.elements.length; i++) {
    for (let j = i + 1; j < resolved.elements.length; j++) {
      const a = resolved.elements[i];
      const b = resolved.elements[j];
      if (EXEMPT_OVERLAP.has(a.type) || EXEMPT_OVERLAP.has(b.type)) continue;
      const boxA = elementBox(a);
      const boxB = elementBox(b);
      const overlap = intersectionArea(boxA, boxB);
      if (overlap <= 0) continue;
      const minArea = Math.min(boxA.width * boxA.height, boxB.width * boxB.height);
      if (overlap < minArea * 0.18) continue;
      // 文本完全落在卡片/图片内时视为标签，不报重叠。
      const aText = TEXT_TYPES.has(a.type);
      const bText = TEXT_TYPES.has(b.type);
      if (aText && CONTAINER_TYPES.has(b.type) && inside(boxA, boxB)) continue;
      if (bText && CONTAINER_TYPES.has(a.type) && inside(boxB, boxA)) continue;
      issues.push({
        path: `elements[${j}].props`,
        message: `元素 "${b.id}" 与 "${a.id}" 重叠约 ${Math.round((overlap / minArea) * 100)}%，请调整位置或尺寸`,
      });
    }
  }

  return issues;
}
