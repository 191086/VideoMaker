import type { ElementComponent } from "../registry";
import { formatNumber } from "../draw";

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

/** 矩阵 / Tensor 组件（DSL type: `matrix`）。 */
export const Matrix: ElementComponent<"matrix"> = ({ element, state, tokens }) => {
  const { props } = element;
  const rows = props.values.length;
  const cols = Math.max(...props.values.map((r) => r.length), 1);
  const bracket = props.bracketColor ?? tokens.color.muted;
  const gap = tokens.space.cellGap;
  const cell = Math.min((props.width - gap * 2) / cols, (props.height - gap * 2) / rows);
  const gridW = cell * cols;
  const gridH = cell * rows;
  const offsetX = (props.width - gridW) / 2;
  const offsetY = (props.height - gridH) / 2;
  const fontSize = Math.max(tokens.type.cellMin, cell * 0.4);
  const stroke = props.stroke ?? tokens.color.border;

  return (
    <g opacity={0.4 + state.draw * 0.6}>
      {props.values.map((row, r) =>
        row.map((value, c) => (
          <g key={`${r}-${c}`}>
            <rect x={offsetX + c * cell} y={offsetY + r * cell} width={cell} height={cell} fill={props.fill ?? "none"} stroke={stroke} strokeWidth={tokens.stroke.fine} />
            <text
              x={offsetX + c * cell + cell / 2}
              y={offsetY + r * cell + cell / 2 + fontSize * 0.35}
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
      <path d={`M ${offsetX - gap} 0 L ${offsetX - tokens.space.bracketGap} 0 L ${offsetX - tokens.space.bracketGap} ${gridH} L ${offsetX - gap} ${gridH}`} stroke={bracket} strokeWidth={tokens.stroke.thick} fill="none" transform={`translate(0 ${offsetY})`} />
      <path d={`M ${offsetX + gridW + gap} 0 L ${offsetX + gridW + tokens.space.bracketGap} 0 L ${offsetX + gridW + tokens.space.bracketGap} ${gridH} L ${offsetX + gridW + gap} ${gridH}`} stroke={bracket} strokeWidth={tokens.stroke.thick} fill="none" transform={`translate(0 ${offsetY})`} />
      {props.label ? (
        <text x={0} y={-tokens.space.labelMd} fontSize={tokens.type.body} fill={props.color ?? tokens.color.label} fontFamily={tokens.font.sans}>
          {props.label}
        </text>
      ) : null}
    </g>
  );
};
