import { useId } from "react";
import type { ElementComponent } from "../registry";
import { measureTextWidth, smoothPath } from "../draw";
import { categoryXs, formatNumber, layoutLegend, lineChartRange } from "../scale";
import { clamp01 } from "../timing";

/** 柱状图组件（DSL type: `bar_chart`）。 */
export const BarChart: ElementComponent<"bar_chart"> = ({ element, state, tokens }) => {
  const { props } = element;
  const w = props.width;
  const h = props.height;
  const data = props.data;
  const n = data.length;
  const labels = props.labels ?? [];
  const maxAbs = Math.max(...data.map(Math.abs), 1);
  const yMax = props.yMax ?? maxAbs * 1.15;
  const labelFont = Math.max(tokens.type.tick, Math.min(tokens.type.caption, Math.round((w / n) * 0.22)));
  const valueFont = Math.max(tokens.type.tick, Math.min(tokens.type.caption, Math.round((w / n) * 0.2)));
  const bottomPad = labels.length > 0 ? labelFont * 1.9 : valueFont * 0.6;
  const plotH = h - bottomPad;
  const slot = w / n;
  const barW = slot * 0.62;
  const fill = props.fill ?? tokens.color.primary;
  const stroke = props.stroke ?? "none";
  const baseline = bottomPad > 0 ? h - bottomPad : h;

  return (
    <g>
      <line x1={0} y1={baseline} x2={w} y2={baseline} stroke={props.color ?? tokens.color.grid} strokeWidth={tokens.stroke.thin} />
      {data.map((value, i) => {
        const barH = (Math.max(value, 0) / yMax) * plotH * state.draw;
        const x = i * slot + (slot - barW) / 2;
        const y = baseline - barH;
        return (
          <g key={i}>
            <rect x={x} y={y} width={barW} height={barH} rx={tokens.radius.bar} fill={fill} stroke={stroke} strokeWidth={tokens.stroke.thin} />
            {state.draw >= 1 ? (
              <text x={x + barW / 2} y={y - tokens.space.labelXs} fontSize={valueFont} fill={props.color ?? tokens.color.soft} fontFamily={tokens.font.sans} textAnchor="middle">
                {formatNumber(value)}
              </text>
            ) : null}
            {labels[i] ? (
              <text x={x + barW / 2} y={baseline + labelFont * 1.3} fontSize={labelFont} fill={props.color ?? tokens.color.muted} fontFamily={tokens.font.sans} textAnchor="middle">
                {labels[i]}
              </text>
            ) : null}
          </g>
        );
      })}
    </g>
  );
};

/** 多条折线的默认配色：循环取强调色，单一配色下也分得开。 */
const SERIES_COLORS = ["accent", "blue", "warm", "primary"] as const;
/** 多条折线依次入场的错峰：后一条比前一条晚 0.3 个绘制进度。 */
const SERIES_STAGGER = 0.3;

/**
 * 折线图组件（DSL type: `line_chart`）：自带坐标轴的数据折线，可画多条 series。
 * x 轴是等距的类目（不是数值坐标）；y 轴没给范围时按数据取整刻度。
 */
export const LineChart: ElementComponent<"line_chart"> = ({ element, state, tokens }) => {
  const { props } = element;
  // React 的 useId 可能带冒号等字符，裁剪 id 只保留安全字符。
  const clipId = useId().replace(/[^a-zA-Z0-9_-]/g, "");
  const w = props.width;
  const h = props.height;
  const seriesCount = props.series.length;
  const count = props.series[0].values.length;
  const { min, max, ticks } = lineChartRange(props.series.flatMap((item) => item.values), props.yMin, props.yMax);
  const textColor = props.color ?? tokens.color.muted;
  const axisStroke = tokens.color.grid;

  const font = Math.max(tokens.type.tick, Math.min(tokens.type.caption, Math.round(h * 0.05)));
  const tickLabels = ticks.map(formatNumber);
  const tickWidth = Math.max(...tickLabels.map((label) => measureTextWidth(label, font)));
  const labels = props.labels ?? [];
  const labelsWidth = labels.length > 0 ? Math.max(...labels.map((label) => measureTextWidth(label, font))) : 0;
  // 图例：多条折线，或至少一条有名字时显示。
  const legendItems = seriesCount > 1 || props.series.some((item) => item.name) ? props.series.map((item, index) => item.name || `系列 ${index + 1}`) : [];
  const legendLine = font * 1.2;
  const legendGap = tokens.space.labelXs;
  const legend = layoutLegend(legendItems.map((name) => legendLine + legendGap + measureTextWidth(name, font)), tokens.space.md, w);
  const legendRows = legend.length > 0 ? legend[legend.length - 1].row + 1 : 0;
  const rowHeight = font * 1.6;

  // 留白：左侧放 y 轴刻度，底部放类目标签与 x 轴名，顶部放图例与 y 轴名。
  const padLeft = tickWidth + tokens.space.labelXs * 2;
  const padRight = Math.max(tokens.space.labelXs, labelsWidth / 2);
  const padBottom = tokens.space.labelXs + (labels.length > 0 ? font * 1.3 : 0) + (props.xLabel ? font * 1.4 : 0);
  const padTop = tokens.space.labelXs + legendRows * rowHeight + (props.yLabel ? font * 1.4 : 0);
  const plot = { x: padLeft, y: padTop, width: Math.max(1, w - padLeft - padRight), height: Math.max(1, h - padBottom - padTop) };
  const sy = (value: number) => plot.y + plot.height * (1 - (value - min) / (max - min || 1));
  const xs = categoryXs(plot.x, plot.width, count);
  // 类目标签过密时隔几个显示一个。
  const labelEvery = labels.length > 1 ? Math.max(1, Math.ceil((labelsWidth * 1.1) / (plot.width / (count - 1)))) : 1;
  const lineWidth = props.strokeWidth ?? tokens.stroke.thick;
  const pointRadius = Math.max(tokens.stroke.heavy, lineWidth * 1.2);
  const axisFont = { fontSize: font, fill: textColor, fontFamily: tokens.font.sans } as const;

  return (
    <g>
      <defs>
        {/* 折线只在绘图区内：超出给定范围的数据点不压到刻度文字上。 */}
        <clipPath id={clipId}>
          <rect x={plot.x} y={plot.y - lineWidth} width={plot.width} height={plot.height + lineWidth * 2} />
        </clipPath>
      </defs>
      {/* 横向网格线 + y 轴刻度 */}
      {ticks.map((value, index) => (
        <g key={`tick-${index}`}>
          <line x1={plot.x} y1={sy(value)} x2={plot.x + plot.width} y2={sy(value)} stroke={axisStroke} strokeWidth={tokens.stroke.hairline} opacity={0.5} />
          <text x={plot.x - tokens.space.labelXs} y={sy(value) + font * 0.35} textAnchor="end" {...axisFont}>
            {tickLabels[index]}
          </text>
        </g>
      ))}
      {/* 轴 */}
      <line x1={plot.x} y1={plot.y} x2={plot.x} y2={plot.y + plot.height} stroke={axisStroke} strokeWidth={tokens.stroke.thin} />
      <line x1={plot.x} y1={plot.y + plot.height} x2={plot.x + plot.width} y2={plot.y + plot.height} stroke={axisStroke} strokeWidth={tokens.stroke.thin} />
      {/* 类目标签 */}
      {labels.map((label, index) =>
        index % labelEvery === 0 ? (
          <text key={`label-${index}`} x={xs[index]} y={plot.y + plot.height + tokens.space.labelXs * 0.5 + font} textAnchor="middle" {...axisFont}>
            {label}
          </text>
        ) : null,
      )}
      {props.xLabel ? (
        <text x={plot.x + plot.width} y={h} textAnchor="end" {...axisFont}>
          {props.xLabel}
        </text>
      ) : null}
      {props.yLabel ? (
        <text x={0} y={padTop - tokens.space.labelXs} {...axisFont}>
          {props.yLabel}
        </text>
      ) : null}
      {/* 图例 */}
      {legend.map((position, index) => {
        const color = props.stroke ?? tokens.color[SERIES_COLORS[index % SERIES_COLORS.length]];
        const x = plot.x + position.x;
        const baseline = position.row * rowHeight + font;
        return (
          <g key={`legend-${index}`}>
            <line x1={x} y1={baseline - font * 0.35} x2={x + legendLine} y2={baseline - font * 0.35} stroke={color} strokeWidth={lineWidth} strokeLinecap="round" />
            <text x={x + legendLine + legendGap} y={baseline} {...axisFont}>
              {legendItems[index]}
            </text>
          </g>
        );
      })}
      {/* 折线：按 series 错峰绘制，数据点在折线画到它时出现。 */}
      {props.series.map((item, index) => {
        const color = props.stroke ?? tokens.color[SERIES_COLORS[index % SERIES_COLORS.length]];
        const progress = clamp01(state.draw * (1 + (seriesCount - 1) * SERIES_STAGGER) - index * SERIES_STAGGER);
        const points = item.values.map((value, i): [number, number] => [xs[i] ?? plot.x, sy(value)]);
        const d = props.smooth ? smoothPath(points) : points.map(([x, y], i) => `${i === 0 ? "M" : "L"} ${x} ${y}`).join(" ");
        const reach = (i: number) => (count > 1 ? i / (count - 1) : 1);
        return (
          <g key={`series-${index}`}>
            <path
              d={d}
              pathLength={1}
              strokeDasharray="1"
              strokeDashoffset={1 - progress}
              stroke={color}
              strokeWidth={lineWidth * (1 + state.highlight * 0.3)}
              strokeLinecap="round"
              strokeLinejoin="round"
              fill="none"
              clipPath={`url(#${clipId})`}
            />
            {props.showPoints !== false
              ? points.map(([x, y], i) => (
                  <circle
                    key={i}
                    cx={x}
                    cy={y}
                    r={pointRadius * (1 + state.highlight * 0.4)}
                    fill={tokens.color.background}
                    stroke={color}
                    strokeWidth={tokens.stroke.fine}
                    opacity={clamp01((progress - reach(i)) * 6 + 1)}
                  />
                ))
              : null}
          </g>
        );
      })}
    </g>
  );
};

/** 矩阵 / Tensor 组件（DSL type: `matrix`）：`stack` 叠出层数表现张量的一个维度，`shape` 标注各维大小。 */
export const Matrix: ElementComponent<"matrix"> = ({ element, state, tokens }) => {
  const { props } = element;
  const rows = props.values.length;
  const cols = Math.max(...props.values.map((r) => r.length), 1);
  const bracket = props.bracketColor ?? tokens.color.muted;
  const gap = tokens.space.cellGap;
  const stroke = props.stroke ?? tokens.color.border;
  const stack = props.stack ?? 1;
  // 叠层：后面的层向右上方错开 layerGap，整个张量（含形状标注）在元素盒里居中。
  const layerGap = stack > 1 ? tokens.space.labelMd : 0;
  const span = (stack - 1) * layerGap;
  // 形状标注（如 2 × 3 × 3）放在右括号右边：先按估算的字宽给它留出位置，网格在剩下的宽度里居中。
  const shapeText = props.shape ? props.shape.join(" × ") : "";
  const estimate = Math.min((props.width - gap * 2) / cols, (props.height - gap * 2) / rows);
  const shapeFont = Math.max(tokens.type.cellMin, Math.min(tokens.type.label, estimate * 0.55));
  const shapeRoom = shapeText ? measureTextWidth(shapeText, shapeFont) + gap + tokens.space.bracketGap + tokens.space.md * 2 : 0;
  const cell = Math.min((props.width - shapeRoom - span - gap * 2) / cols, (props.height - span - gap * 2) / rows);
  const gridW = cell * cols;
  const gridH = cell * rows;
  const offsetX = (props.width - shapeRoom - gridW - span) / 2;
  const offsetY = (props.height - gridH - span) / 2;
  // 最前面的一层在左下角。
  const frontY = offsetY + span;
  const fontSize = Math.max(tokens.type.cellMin, cell * 0.4);

  return (
    <g opacity={0.4 + state.draw * 0.6}>
      {/* 后面的层只画轮廓，随绘制进度由前向后逐层出现。 */}
      {Array.from({ length: stack - 1 }, (_, index) => stack - 1 - index).map((layer) => (
        <g key={`layer-${layer}`} opacity={0.75 * clamp01(state.draw * stack - layer)}>
          {props.values.map((row, r) =>
            row.map((value, c) => (
              <rect
                key={`${r}-${c}`}
                x={offsetX + layer * layerGap + c * cell}
                y={frontY - layer * layerGap + r * cell}
                width={cell}
                height={cell}
                fill="none"
                stroke={stroke}
                strokeWidth={tokens.stroke.fine}
              />
            )),
          )}
        </g>
      ))}
      {props.values.map((row, r) =>
        row.map((value, c) => (
          <g key={`${r}-${c}`}>
            <rect x={offsetX + c * cell} y={frontY + r * cell} width={cell} height={cell} fill={props.fill ?? "none"} stroke={stroke} strokeWidth={tokens.stroke.fine} />
            <text
              x={offsetX + c * cell + cell / 2}
              y={frontY + r * cell + cell / 2 + fontSize * 0.35}
              fontSize={fontSize}
              fill={props.color ?? tokens.color.text}
              fontFamily={tokens.font.sans}
              textAnchor="middle"
            >
              {formatNumber(value)}
            </text>
          </g>
        )),
      )}
      {/* 括号 */}
      <path d={`M ${offsetX - gap} 0 L ${offsetX - tokens.space.bracketGap} 0 L ${offsetX - tokens.space.bracketGap} ${gridH} L ${offsetX - gap} ${gridH}`} stroke={bracket} strokeWidth={tokens.stroke.thick} fill="none" transform={`translate(0 ${frontY})`} />
      <path d={`M ${offsetX + gridW + gap} 0 L ${offsetX + gridW + tokens.space.bracketGap} 0 L ${offsetX + gridW + tokens.space.bracketGap} ${gridH} L ${offsetX + gridW + gap} ${gridH}`} stroke={bracket} strokeWidth={tokens.stroke.thick} fill="none" transform={`translate(0 ${frontY})`} />
      {shapeText ? (
        <text
          x={offsetX + gridW + gap + tokens.space.bracketGap + tokens.space.md}
          y={frontY + gridH / 2 + shapeFont * 0.35}
          fontSize={shapeFont}
          fill={props.color ?? tokens.color.label}
          fontFamily={tokens.font.sans}
        >
          {shapeText}
        </text>
      ) : null}
      {props.label ? (
        <text x={0} y={-tokens.space.labelMd} fontSize={tokens.type.body} fill={props.color ?? tokens.color.label} fontFamily={tokens.font.sans}>
          {props.label}
        </text>
      ) : null}
    </g>
  );
};

/**
 * 特征图 / 权重矩阵组件（DSL type: `feature_map`，PRD §5.3.3~5.3.4）。
 * 二维 0~1 网格按值深浅着色（强调色随项目配色切换），表达 Feature Map、Attention 权重、
 * IoU / 置信度矩阵；focus 是高亮窗口（卷积核位置），track 驱动 "focus.row"/"focus.col"
 * 即可让窗口在网格上滑动。
 */
export const FeatureMap: ElementComponent<"feature_map"> = ({ element, state, tokens }) => {
  const { props } = element;
  const rows = props.values.length;
  const cols = Math.max(...props.values.map((row) => row.length), 1);
  const gap = tokens.space.cellGap / 2;
  const cell = Math.max(
    0,
    Math.min((props.width - gap * (cols - 1)) / cols, (props.height - gap * (rows - 1)) / rows),
  );
  const gridW = cell * cols + gap * (cols - 1);
  const gridH = cell * rows + gap * (rows - 1);
  const offsetX = (props.width - gridW) / 2;
  const offsetY = (props.height - gridH) / 2;
  const fill = props.fill ?? tokens.color.primary;
  const showValues = props.showValues === true && cell >= tokens.type.cellMin * 1.4;
  const valueFont = Math.max(tokens.type.cellMin, Math.min(tokens.type.caption, cell * 0.34));

  const focus = props.focus;
  const focusColor = props.focusColor ?? tokens.color.accent;

  return (
    <g opacity={0.35 + state.draw * 0.65}>
      {props.values.map((row, r) =>
        row.map((value, c) => (
          <g key={`${r}-${c}`}>
            <rect
              x={offsetX + c * (cell + gap)}
              y={offsetY + r * (cell + gap)}
              width={cell}
              height={cell}
              rx={tokens.radius.box}
              fill={fill}
              // 深色背景上低值格子也要可辨：透明度有 0.12 的下限，其余按值线性加深。
              fillOpacity={0.12 + 0.88 * clamp01(value)}
              stroke={tokens.color.border}
              strokeWidth={tokens.stroke.fine}
            />
            {showValues ? (
              <text
                x={offsetX + c * (cell + gap) + cell / 2}
                y={offsetY + r * (cell + gap) + cell / 2 + valueFont * 0.35}
                fontSize={valueFont}
                fill={tokens.color.text}
                fontFamily={tokens.font.sans}
                textAnchor="middle"
              >
                {formatNumber(value)}
              </text>
            ) : null}
          </g>
        )),
      )}
      {focus ? (
        <rect
          x={offsetX + focus.col * (cell + gap) - tokens.stroke.medium}
          y={offsetY + focus.row * (cell + gap) - tokens.stroke.medium}
          width={focus.cols * (cell + gap) - gap + tokens.stroke.medium * 2}
          height={focus.rows * (cell + gap) - gap + tokens.stroke.medium * 2}
          rx={tokens.radius.box}
          fill="none"
          stroke={focusColor}
          strokeWidth={tokens.stroke.medium}
        />
      ) : null}
      {props.label ? (
        <text
          x={offsetX}
          y={-tokens.space.labelMd}
          fontSize={tokens.type.body}
          fill={props.color ?? tokens.color.label}
          fontFamily={tokens.font.sans}
        >
          {props.label}
        </text>
      ) : null}
    </g>
  );
};
