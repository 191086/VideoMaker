import type {
  ElementProps,
  MotionType,
  Scene,
  SceneAnimation,
  SceneElement,
  SceneLayout,
  StylePreset,
} from "@videomaker/scene-dsl";
import { layoutElementIds } from "@videomaker/scene-dsl";
import { MATH_FONT, SANS_FONT, measureTextWidth, rectBorderPoint, splitLines } from "./draw";
import { CANVAS_WIDTH, COLOR, EASING, SAFE_AREA, SPACE, TYPE, ZONES } from "./theme";

/**
 * 布局原型引擎。
 *
 * LLM 只负责选择 archetype 并填写内容槽位；这里把槽位展开为带确定几何的元素。
 * 坐标、字号、间距、注释落点全部由代码计算，模型物理上做不出「标签压在曲线上」。
 * 绝对坐标 elements 仍然保留为 escape hatch。
 */

const clamp = (value: number, min: number, max: number) => Math.min(max, Math.max(min, value));

export interface LayoutExpansion {
  elements: SceneElement[];
  animations: SceneAnimation[];
}

const DENSITY_SCALE = { compact: 0.9, normal: 1, comfortable: 1.1 } as const;

const PALETTES = {
  emerald: { accent: "#34D399", warm: "#F59E0B", blue: "#60A5FA", warmLight: "#FBBF24", danger: "#F87171", dangerLight: "#FCA5A5" },
  blue: { accent: "#60A5FA", warm: "#FBBF24", blue: "#93C5FD", warmLight: "#FDE68A", danger: "#F87171", dangerLight: "#FCA5A5" },
  violet: { accent: "#A78BFA", warm: "#F472B6", blue: "#C4B5FD", warmLight: "#FBCFE8", danger: "#FB7185", dangerLight: "#FECDD3" },
  amber: { accent: "#FBBF24", warm: "#F97316", blue: "#FCD34D", warmLight: "#FDE68A", danger: "#FB923C", dangerLight: "#FED7AA" },
} as const;

/** 把默认配色替换为项目 palette；只替换已知的默认色，不碰用户显式指定的其他颜色。 */
function applyStyle(elements: SceneElement[], style: StylePreset | undefined): SceneElement[] {
  if (!style) return elements;
  const palette = PALETTES[style.palette];
  const map = new Map<string, string>([
    ["#34D399", palette.accent],
    ["#60A5FA", palette.blue],
    ["#F59E0B", palette.warm],
    ["#FBBF24", palette.warmLight],
    ["#F87171", palette.danger],
    ["#FCA5A5", palette.dangerLight],
  ]);
  return elements.map((element) => {
    const props = { ...element.props };
    let changed = false;
    for (const key of ["color", "stroke", "fill"] as const) {
      const value = props[key];
      if (typeof value === "string" && value.startsWith("#")) {
        const next = map.get(value.toUpperCase());
        if (next) {
          props[key] = next;
          changed = true;
        }
      }
    }
    return changed ? ({ ...element, props } as SceneElement) : element;
  });
}

/** 信息密度：目前作用于文本/公式字号，容器几何保持稳定。 */
function applyDensity(
  elements: SceneElement[],
  density: "compact" | "normal" | "comfortable",
  fontScale = 1,
): SceneElement[] {
  const scale = DENSITY_SCALE[density] * fontScale;
  if (scale === 1) return elements;
  return elements.map((element) => {
    if ((element.type === "text" || element.type === "formula") && typeof element.props.fontSize === "number") {
      return {
        ...element,
        props: { ...element.props, fontSize: Math.round(element.props.fontSize * scale) },
      } as SceneElement;
    }
    return element;
  });
}

/** 动效强度：缩放原型默认动画的时间窗口。 */
function applyMotion(animations: SceneAnimation[], motion: MotionType | undefined): SceneAnimation[] {
  const scale = motion === "calm" ? 1.15 : motion === "energetic" ? 0.85 : 1;
  if (scale === 1) return animations;
  return animations.map((animation) => ({
    ...animation,
    start: Math.round(animation.start * scale * 100) / 100,
    end: Math.round(animation.end * scale * 100) / 100,
  }));
}

const text = (id: string, props: ElementProps<"text">): SceneElement => ({ id, type: "text", props });
const formula = (id: string, props: ElementProps<"formula">): SceneElement => ({ id, type: "formula", props });
const shape = (id: string, props: ElementProps<"shape">): SceneElement => ({ id, type: "shape", props });
const arrow = (id: string, props: ElementProps<"arrow">): SceneElement => ({ id, type: "arrow", props });
const axes = (id: string, props: ElementProps<"coordinate_system">): SceneElement => ({ id, type: "coordinate_system", props });
const curve = (id: string, props: ElementProps<"function_curve">): SceneElement => ({ id, type: "function_curve", props });
const flow = (id: string, props: ElementProps<"flowchart">): SceneElement => ({ id, type: "flowchart", props });
const barChart = (id: string, props: ElementProps<"bar_chart">): SceneElement => ({ id, type: "bar_chart", props });

const fade = (target: string, start: number, end: number): SceneAnimation => ({
  type: "fade_in",
  target,
  start,
  end,
  easing: EASING.enter,
});
const draw = (target: string, start: number, end: number): SceneAnimation => ({
  type: "draw",
  target,
  start,
  end,
  easing: EASING.standard,
});

function titleElement(scene: Scene, textValue: string): SceneElement {
  return text("title", {
    x: ZONES.title.x,
    y: 220,
    width: ZONES.title.width,
    height: 90,
    text: textValue,
    fontSize: TYPE.title,
    fontWeight: "bold",
    align: "center",
    valign: "middle",
    color: COLOR.text,
  });
}

// ---------------------------------------------------------------------------
// hero_statement
// ---------------------------------------------------------------------------

function heroStatement(scene: Scene, layout: Extract<SceneLayout, { archetype: "hero_statement" }>): LayoutExpansion {
  const { kicker, headline, sub } = layout.slots;
  const elements: SceneElement[] = [titleElement(scene, scene.title)];

  if (kicker) {
    elements.push(
      text("kicker", {
        x: ZONES.body.x,
        y: 330,
        width: ZONES.body.width,
        height: 48,
        text: kicker,
        fontSize: 30,
        fontWeight: "medium",
        align: "center",
        valign: "middle",
        color: COLOR.muted,
      }),
    );
  }

  const headlineSize = headline.length > 48 ? TYPE.title : headline.length > 28 ? 72 : TYPE.display;
  elements.push(
    text("headline", {
      x: ZONES.body.x,
      y: 390,
      width: ZONES.body.width,
      height: 600,
      text: headline,
      fontSize: headlineSize,
      fontWeight: "bold",
      align: "center",
      valign: "middle",
      color: COLOR.text,
    }),
  );

  if (sub) {
    elements.push(
      shape("rule", {
        x: CANVAS_WIDTH / 2 - 100,
        y: 1000,
        width: 200,
        height: 4,
        shape: "rect",
        fill: COLOR.accent,
        radius: 2,
      }),
      text("sub", {
        x: 120,
        y: 1030,
        width: 840,
        height: 280,
        text: sub,
        fontSize: TYPE.subtitle,
        align: "center",
        valign: "top",
        color: COLOR.muted,
      }),
    );
  }

  const animations: SceneAnimation[] = [fade("title", 0, 0.4)];
  if (kicker) animations.push(fade("kicker", 0.1, 0.5));
  animations.push(fade("headline", 0.15, 0.85));
  if (sub) {
    animations.push(fade("rule", 0.65, 0.95));
    animations.push(fade("sub", 0.85, 1.5));
  }
  return { elements, animations };
}

// ---------------------------------------------------------------------------
// curve_annotation
// ---------------------------------------------------------------------------

function curveAnnotation(
  scene: Scene,
  layout: Extract<SceneLayout, { archetype: "curve_annotation" }>,
): LayoutExpansion {
  const { title, chart, annotation, formula: formulaText, caption } = layout.slots;
  const elements: SceneElement[] = [titleElement(scene, title)];

  const box = { x: 100, y: 360, width: 880, height: 780 };
  const rangeProps = {
    xMin: chart.xMin,
    xMax: chart.xMax,
    yMin: chart.yMin,
    yMax: chart.yMax,
    xLabel: chart.xLabel,
    yLabel: chart.yLabel,
  };
  elements.push(
    axes("axes", { ...box, ...rangeProps, ticks: 8, stroke: COLOR.border, color: COLOR.muted }),
    curve("curve", {
      ...box,
      ...rangeProps,
      points: chart.points,
      smooth: chart.smooth,
      areaFill: chart.areaFill,
      stroke: COLOR.accent,
      strokeWidth: 5,
    }),
  );

  // 数据坐标 → 画布坐标。
  const xSpan = Math.max(1e-6, chart.xMax - chart.xMin);
  const ySpan = Math.max(1e-6, chart.yMax - chart.yMin);
  const px = box.x + ((annotation.at.x - chart.xMin) / xSpan) * box.width;
  const py = box.y + ((chart.yMax - annotation.at.y) / ySpan) * box.height;
  const markerX = clamp(px - 12, box.x, box.x + box.width - 24);
  const markerY = clamp(py - 12, box.y, box.y + box.height - 24);
  elements.push(
    shape("marker", {
      x: markerX,
      y: markerY,
      width: 24,
      height: 24,
      shape: "circle",
      fill: COLOR.accentWarm,
      stroke: "#FBBF24",
      strokeWidth: 3,
    }),
  );

  // 注释卡片优先放在数据点上方；空间不足时放到下方。
  const annW = 360;
  const annH = 110;
  let ax = clamp(px - annW / 2, SAFE_AREA.left, CANVAS_WIDTH - SAFE_AREA.right - annW);
  let ay = py - annH - 140;
  const above = ay >= box.y + 10;
  if (!above) ay = py + 70;
  ay = clamp(ay, box.y, box.y + box.height - annH);
  elements.push(
    text("annotation", {
      x: ax,
      y: ay,
      width: annW,
      height: annH,
      text: annotation.text,
      fontSize: 34,
      align: "center",
      valign: "middle",
      color: "#FCA5A5",
      fill: "#111827",
      stroke: "#F87171",
      strokeWidth: 2,
      radius: 14,
    }),
  );
  elements.push(
    arrow("annotation_arrow", {
      x: ax + annW / 2,
      y: above ? ay + annH : ay,
      x1: ax + annW / 2,
      y1: above ? ay + annH : ay,
      x2: markerX + 12,
      y2: markerY + 12,
      stroke: "#F87171",
      strokeWidth: 3,
      head: "end",
    }),
  );

  if (formulaText) {
    elements.push(
      formula("formula", {
        x: ZONES.body.x,
        y: 1200,
        width: ZONES.body.width,
        height: 90,
        text: formulaText,
        fontSize: 52,
        align: "center",
        valign: "middle",
      }),
    );
  }
  if (caption) {
    elements.push(
      text("caption", {
        x: ZONES.body.x,
        y: 1310,
        width: ZONES.body.width,
        height: 80,
        text: caption,
        fontSize: TYPE.body,
        align: "center",
        valign: "middle",
        color: COLOR.muted,
      }),
    );
  }

  const animations: SceneAnimation[] = [
    fade("title", 0, 0.4),
    draw("axes", 0.3, 1.0),
    draw("curve", 0.8, 2.6),
    fade("marker", 2.4, 2.8),
    fade("annotation", 2.8, 3.4),
    draw("annotation_arrow", 3.2, 3.7),
  ];
  if (formulaText) animations.push(fade("formula", 1.4, 2.2));
  if (caption) animations.push(fade("caption", 3.4, 4.0));
  return { elements, animations };
}

// ---------------------------------------------------------------------------
// bar_comparison
// ---------------------------------------------------------------------------

function barComparison(scene: Scene, layout: Extract<SceneLayout, { archetype: "bar_comparison" }>): LayoutExpansion {
  const { title, chart, annotation, formula: formulaText, caption } = layout.slots;
  const elements: SceneElement[] = [titleElement(scene, title)];

  const box = { x: 100, y: 360, width: 880, height: 780 };
  const n = chart.data.length;
  const maxAbs = Math.max(...chart.data.map(Math.abs), 1);
  const yMax = maxAbs * 1.15;
  elements.push(
    barChart("chart", {
      ...box,
      data: chart.data,
      labels: chart.labels,
      yMax,
      fill: COLOR.accentBlue,
      stroke: "none",
    }),
  );

  // 与 BarChart 组件的内部布局保持一致，计算被注释柱子的顶部。
  const labelFont = Math.max(TYPE.tick, Math.min(TYPE.caption, Math.round((box.width / n) * 0.22)));
  const bottomPad = chart.labels ? labelFont * 1.9 : labelFont * 0.6;
  const baseline = box.y + box.height - bottomPad;
  const plotH = box.height - bottomPad;
  const slot = box.width / n;
  const index = clamp(annotation.index, 0, n - 1);
  const barH = (Math.max(chart.data[index], 0) / yMax) * plotH;
  const barCx = box.x + index * slot + slot / 2;
  const barTop = baseline - barH;
  const markerX = clamp(barCx - 12, box.x, box.x + box.width - 24);
  const markerY = clamp(barTop - 12, box.y, box.y + box.height - 24);
  elements.push(
    shape("marker", {
      x: markerX,
      y: markerY,
      width: 24,
      height: 24,
      shape: "circle",
      fill: COLOR.accentWarm,
      stroke: "#FBBF24",
      strokeWidth: 3,
    }),
  );

  const annW = 360;
  const annH = 110;
  const ax = clamp(barCx - annW / 2, SAFE_AREA.left, CANVAS_WIDTH - SAFE_AREA.right - annW);
  let ay = barTop - annH - 40;
  const above = ay >= box.y + 10;
  if (!above) ay = barTop + 40;
  ay = clamp(ay, box.y, box.y + box.height - annH);
  elements.push(
    text("annotation", {
      x: ax,
      y: ay,
      width: annW,
      height: annH,
      text: annotation.text,
      fontSize: 34,
      align: "center",
      valign: "middle",
      color: "#FCA5A5",
      fill: "#111827",
      stroke: "#F87171",
      strokeWidth: 2,
      radius: 14,
    }),
  );
  elements.push(
    arrow("annotation_arrow", {
      x: ax + annW / 2,
      y: above ? ay + annH : ay,
      x1: ax + annW / 2,
      y1: above ? ay + annH : ay,
      x2: markerX + 12,
      y2: markerY + 12,
      stroke: "#F87171",
      strokeWidth: 3,
      head: "end",
    }),
  );

  if (formulaText) {
    elements.push(
      formula("formula", {
        x: ZONES.body.x,
        y: 1200,
        width: ZONES.body.width,
        height: 90,
        text: formulaText,
        fontSize: 52,
        align: "center",
        valign: "middle",
      }),
    );
  }
  if (caption) {
    elements.push(
      text("caption", {
        x: ZONES.body.x,
        y: 1310,
        width: ZONES.body.width,
        height: 80,
        text: caption,
        fontSize: TYPE.body,
        align: "center",
        valign: "middle",
        color: COLOR.muted,
      }),
    );
  }

  const animations: SceneAnimation[] = [
    fade("title", 0, 0.4),
    draw("chart", 0.4, 2.2),
    fade("marker", 2.0, 2.4),
    fade("annotation", 2.4, 3.0),
    draw("annotation_arrow", 2.8, 3.3),
  ];
  if (formulaText) animations.push(fade("formula", 1.6, 2.2));
  if (caption) animations.push(fade("caption", 3.2, 3.8));
  return { elements, animations };
}

// ---------------------------------------------------------------------------
// pipeline
// ---------------------------------------------------------------------------

function pipeline(scene: Scene, layout: Extract<SceneLayout, { archetype: "pipeline" }>): LayoutExpansion {
  const { title, steps, note } = layout.slots;
  const elements: SceneElement[] = [titleElement(scene, title)];

  const box = { x: 120, y: 360, width: 840, height: 960 };
  const n = steps.length;
  let nodeH = n <= 4 ? 120 : 110;
  const gap = n <= 4 ? 90 : 50;
  let total = n * nodeH + (n - 1) * gap;
  if (total > box.height) {
    nodeH = Math.max(78, Math.floor((box.height - (n - 1) * gap) / n));
    total = n * nodeH + (n - 1) * gap;
  }
  const startY = Math.max(0, (box.height - total) / 2);
  const nodes = steps.map((step, i) => ({
    id: `step_${i + 1}`,
    label: step.detail ? `${step.label}\n${step.detail}` : step.label,
    x: 80,
    y: startY + i * (nodeH + gap),
    width: 680,
    height: nodeH,
  }));
  elements.push(
    flow("flow", {
      ...box,
      nodes,
      edges: steps.slice(1).map((_, i) => ({ from: `step_${i + 1}`, to: `step_${i + 2}` })),
      direction: "down",
      stroke: COLOR.accentBlue,
      strokeWidth: 3,
      color: COLOR.muted,
    }),
  );

  if (note) {
    elements.push(
      text("note", {
        x: ZONES.body.x,
        y: 1360,
        width: ZONES.body.width,
        height: 80,
        text: note,
        fontSize: TYPE.body,
        align: "center",
        valign: "middle",
        color: COLOR.muted,
      }),
    );
  }

  const animations: SceneAnimation[] = [fade("title", 0, 0.4), draw("flow", 0.4, 3.2)];
  if (note) animations.push(fade("note", 3.0, 3.6));
  return { elements, animations };
}

// ---------------------------------------------------------------------------
// token_attention
// ---------------------------------------------------------------------------

function tokenAttention(
  scene: Scene,
  layout: Extract<SceneLayout, { archetype: "token_attention" }>,
): LayoutExpansion {
  const { title, tokens, focus, note } = layout.slots;
  const elements: SceneElement[] = [titleElement(scene, title)];

  const box = { x: 80, y: 380, width: 920, height: 420 };
  const n = tokens.length;
  const cols = n <= 3 ? n : n <= 4 ? 2 : n <= 6 ? 3 : 4;
  const rows = Math.ceil(n / cols);
  const chipW = cols <= 3 ? 240 : 212;
  const chipH = 100;
  const gapX = SPACE.md;
  const gapY = SPACE.md + 4;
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
  tokens.forEach((token, i) => {
    if (i === focusIndex) return;
    const chip = chipAt(i);
    const weight = token.weight ?? 0.35;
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
        stroke: COLOR.accentBlue,
        strokeWidth: 2 + weight * 4,
        opacity: 0.3 + weight * 0.5,
        head: "end",
      }),
    );
  });

  tokens.forEach((token, i) => {
    const chip = chipAt(i);
    const isFocus = i === focusIndex;
    elements.push(
      flow(`token_${i + 1}`, {
        ...chip,
        nodes: [
          {
            id: "chip",
            label: token.text,
            x: 0,
            y: 0,
            width: chip.width,
            height: chip.height,
          },
        ],
        edges: [],
        direction: "right",
        stroke: isFocus ? COLOR.accentWarm : COLOR.accentBlue,
        strokeWidth: isFocus ? 4 : 2,
        fill: isFocus ? "#3A2E12" : COLOR.panel,
      }),
    );
  });

  elements.push(
    shape("focus", {
      x: focusChip.x - 8,
      y: focusChip.y - 8,
      width: chipW + 16,
      height: chipH + 16,
      shape: "rect",
      fill: "none",
      stroke: COLOR.accentWarm,
      strokeWidth: 4,
      radius: 16,
    }),
  );

  if (note) {
    elements.push(
      text("note", {
        x: ZONES.body.x,
        y: 880,
        width: ZONES.body.width,
        height: 120,
        text: note,
        fontSize: TYPE.body,
        align: "center",
        valign: "middle",
        color: COLOR.muted,
      }),
    );
  }

  const animations: SceneAnimation[] = [fade("title", 0, 0.4)];
  tokens.forEach((_, i) => animations.push(draw(`token_${i + 1}`, 0.4 + i * 0.12, 0.8 + i * 0.12)));
  tokens.forEach((_, i) => {
    if (i !== focusIndex) animations.push(draw(`attn_${i + 1}`, 1.5 + i * 0.08, 2.1 + i * 0.08));
  });
  animations.push(fade("focus", 1.4, 1.9));
  if (note) animations.push(fade("note", 2.6, 3.2));
  return { elements, animations };
}

/** 展开 layout：返回原型生成的元素与默认动画。 */
export function expandLayout(scene: Scene, layout: SceneLayout): LayoutExpansion {
  const expansion = (() => {
    switch (layout.archetype) {
      case "hero_statement":
        return heroStatement(scene, layout);
      case "curve_annotation":
        return curveAnnotation(scene, layout);
      case "bar_comparison":
        return barComparison(scene, layout);
      case "pipeline":
        return pipeline(scene, layout);
      case "token_attention":
        return tokenAttention(scene, layout);
    }
  })();
  const style = scene.style;
  return {
    elements: applyStyle(
      applyDensity(expansion.elements, layout.density ?? "normal", style?.fontScale ?? 1),
      style,
    ),
    animations: applyMotion(expansion.animations, style?.motion),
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
  const left = SAFE_AREA.left;
  const top = SAFE_AREA.top;
  const right = CANVAS_WIDTH - SAFE_AREA.right;
  const bottom = SAFE_AREA.bottom;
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
        start: Math.round(animation.start * factor * 100) / 100,
        end: Math.round(animation.end * factor * 100) / 100,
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

const EXEMPT_OVERLAP = new Set(["arrow", "function_curve", "coordinate_system", "flowchart", "bar_chart"]);
const CONTAINER_TYPES = new Set(["shape", "bounding_box", "image", "bar_chart", "matrix"]);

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

/** 检查元素包围盒越界、重叠、文本溢出、字号与对比度。 */
export function validateLayout(scene: Scene): LayoutIssue[] {
  const issues: LayoutIssue[] = [];
  const left = SAFE_AREA.left;
  const top = SAFE_AREA.top;
  const right = CANVAS_WIDTH - SAFE_AREA.right;
  const bottom = SAFE_AREA.bottom;

  scene.elements.forEach((element, index) => {
    const box = elementBox(element);
    if (box.x < left - 1 || box.y < top - 1 || box.x + box.width > right + 1 || box.y + box.height > bottom + 1) {
      issues.push({
        path: `elements[${index}].props`,
        message: `元素 "${element.id}" 越出安全区（x ${Math.round(box.x)}~${Math.round(box.x + box.width)}，y ${Math.round(box.y)}~${Math.round(box.y + box.height)}）`,
      });
    }

    if (element.type === "text" || element.type === "formula") {
      const fontSize = element.props.fontSize ?? (element.type === "text" ? TYPE.subtitle : TYPE.title);
      if (fontSize < TYPE.tick) {
        issues.push({ path: `elements[${index}].props.fontSize`, message: `元素 "${element.id}" 字号 ${fontSize}px 低于最小可读字号 ${TYPE.tick}px` });
      }
      const text = element.props.text ?? "";
      const fontFamily = element.type === "formula" ? MATH_FONT : SANS_FONT;
      const longestLine = Math.max(
        ...text.split("\n").map((line) => measureTextWidth(line, fontSize, element.props.fontWeight ?? "normal", fontFamily)),
        0,
      );
      if (element.type === "formula" && longestLine > element.props.width * 1.1) {
        issues.push({
          path: `elements[${index}].props.text`,
          message: `公式 "${element.id}" 实测宽度约 ${Math.round(longestLine)}px，超过容器 ${Math.round(element.props.width)}px`,
        });
      }
      if (element.type === "text") {
        const lines = splitLines(text, element.props.width, fontSize, element.props.fontWeight ?? "normal", SANS_FONT);
        const required = lines.length * fontSize * 1.3;
        if (required > element.props.height * 1.25) {
          issues.push({
            path: `elements[${index}].props.height`,
            message: `文本 "${element.id}" 预计需要 ${Math.round(required)}px 高度，超过容器 ${Math.round(element.props.height)}px`,
          });
        }
      }
    }
  });

  for (let i = 0; i < scene.elements.length; i++) {
    for (let j = i + 1; j < scene.elements.length; j++) {
      const a = scene.elements[i];
      const b = scene.elements[j];
      if (EXEMPT_OVERLAP.has(a.type) || EXEMPT_OVERLAP.has(b.type)) continue;
      const boxA = elementBox(a);
      const boxB = elementBox(b);
      const overlap = intersectionArea(boxA, boxB);
      if (overlap <= 0) continue;
      const minArea = Math.min(boxA.width * boxA.height, boxB.width * boxB.height);
      if (overlap < minArea * 0.18) continue;
      // 文本完全落在卡片/图片内时视为标签，不报重叠。
      const aText = a.type === "text" || a.type === "formula";
      const bText = b.type === "text" || b.type === "formula";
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
