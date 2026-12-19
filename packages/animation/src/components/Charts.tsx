import type { ElementComponent } from "../registry";
import { formatNumber, makeScaler, niceStep, smoothPath, tickValues } from "../draw";

/** 坐标系组件（DSL type: `coordinate_system`）：网格 + 轴 + 「整」刻度。 */
export const CoordinateSystem: ElementComponent<"coordinate_system"> = ({ element, state, tokens }) => {
  const { props } = element;
  const w = props.width;
  const h = props.height;
  const stroke = props.stroke ?? tokens.color.grid;
  const strokeWidth = props.strokeWidth ?? tokens.stroke.thin;
  const { sx, sy } = makeScaler(w, h, props);

  const xSpan = Math.abs(props.xMax - props.xMin);
  const ySpan = Math.abs(props.yMax - props.yMin);
  const xStep = niceStep(xSpan, Math.max(2, props.ticks));
  const yStep = niceStep(ySpan, Math.max(2, props.ticks));
  const xTicks = tickValues(Math.min(props.xMin, props.xMax), Math.max(props.xMin, props.xMax), xStep);
  const yTicks = tickValues(Math.min(props.yMin, props.yMax), Math.max(props.yMin, props.yMax), yStep);

  const xAxisY = props.yMin < 0 && props.yMax > 0 ? sy(0) : h;
  const yAxisX = props.xMin < 0 && props.xMax > 0 ? sx(0) : 0;
  const tickFont = Math.max(tokens.type.tick, Math.min(tokens.type.caption, Math.round(h * 0.03)));

  // 标签过密时隔一个显示。
  const xLabelEvery = xTicks.length > 1 && w / (xTicks.length - 1) < tickFont * 3.2 ? 2 : 1;
  const yLabelEvery = yTicks.length > 1 && h / (yTicks.length - 1) < tickFont * 1.6 ? 2 : 1;

  return (
    <g opacity={0.35 + state.draw * 0.65}>
      {/* 网格 */}
      {xTicks.map((xv, i) => (
        <line key={`vx${i}`} x1={sx(xv)} y1={0} x2={sx(xv)} y2={h} stroke={stroke} strokeWidth={tokens.stroke.hairline} opacity={0.35 * state.draw} />
      ))}
      {yTicks.map((yv, i) => (
        <line key={`hy${i}`} x1={0} y1={sy(yv)} x2={w} y2={sy(yv)} stroke={stroke} strokeWidth={tokens.stroke.hairline} opacity={0.35 * state.draw} />
      ))}
      {/* 轴 */}
      <path
        d={`M 0 ${xAxisY} L ${w} ${xAxisY}`}
        pathLength={1}
        strokeDasharray="1"
        strokeDashoffset={1 - state.draw}
        stroke={stroke}
        strokeWidth={strokeWidth * 1.5}
        fill="none"
      />
      <path
        d={`M ${yAxisX} ${h} L ${yAxisX} 0`}
        pathLength={1}
        strokeDasharray="1"
        strokeDashoffset={1 - state.draw}
        stroke={stroke}
        strokeWidth={strokeWidth * 1.5}
        fill="none"
      />
      {/* 刻度标签 */}
      <g opacity={state.draw} fill={props.color ?? tokens.color.muted} fontSize={tickFont} fontFamily={tokens.font.sans}>
        {xTicks.map((xv, i) =>
          i % xLabelEvery === 0 ? (
            <text key={`xt${i}`} x={sx(xv)} y={xAxisY + tickFont * 1.2} textAnchor={i === 0 ? "start" : i === xTicks.length - 1 ? "end" : "middle"}>
              {formatNumber(xv)}
            </text>
          ) : null,
        )}
        {yTicks.map((yv, i) =>
          i % yLabelEvery === 0 && i > 0 ? (
            <text key={`yt${i}`} x={yAxisX - tokens.space.labelXs} y={sy(yv) + tickFont * 0.35} textAnchor="end">
              {formatNumber(yv)}
            </text>
          ) : null,
        )}
      </g>
      {props.xLabel ? (
        <text x={w} y={xAxisY - tokens.space.labelMd} fontSize={tickFont} fill={props.color ?? tokens.color.label} fontFamily={tokens.font.sans} textAnchor="end">
          {props.xLabel}
        </text>
      ) : null}
      {props.yLabel ? (
        <text x={yAxisX + tokens.space.labelMd} y={tickFont} fontSize={tickFont} fill={props.color ?? tokens.color.label} fontFamily={tokens.font.sans}>
          {props.yLabel}
        </text>
      ) : null}
    </g>
  );
};

/** 函数曲线 / 折线组件（DSL type: `function_curve`），points 使用数据坐标。 */
export const FunctionCurve: ElementComponent<"function_curve"> = ({ element, state, tokens }) => {
  const { props } = element;
  const { sx, sy } = makeScaler(props.width, props.height, props);
  const pts: Array<[number, number]> = props.points.map((p) => [sx(p.x), sy(p.y)]);
  const d = props.smooth ? smoothPath(pts) : pts.map(([x, y], i) => `${i === 0 ? "M" : "L"} ${x} ${y}`).join(" ");
  const stroke = props.stroke ?? tokens.color.accent;
  const strokeWidth = props.strokeWidth ?? tokens.stroke.heavy;

  return (
    <g>
      {props.areaFill && pts.length > 1 ? (
        <path
          d={`${d} L ${pts[pts.length - 1][0]} ${sy(props.yMin)} L ${pts[0][0]} ${sy(props.yMin)} Z`}
          fill={props.fill ?? stroke}
          fillOpacity={0.18 * state.draw}
          stroke="none"
        />
      ) : null}
      <path
        d={d}
        pathLength={1}
        strokeDasharray="1"
        strokeDashoffset={1 - state.draw}
        stroke={stroke}
        strokeWidth={strokeWidth * (1 + state.highlight * 0.3)}
        strokeLinecap="round"
        strokeLinejoin="round"
        fill="none"
      />
      {props.label ? (
        <text x={pts[0][0]} y={pts[0][1] - tokens.space.labelLg} fontSize={tokens.type.body} fill={stroke} fontFamily={tokens.font.sans}>
          {props.label}
        </text>
      ) : null}
    </g>
  );
};
