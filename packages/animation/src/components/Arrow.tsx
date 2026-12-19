import type { ElementComponent } from "../registry";
import { SANS_FONT, arrowHead } from "../draw";
import { TYPE } from "../theme";

/** 箭头 / 连线组件（DSL type: `arrow`），端点为画布绝对坐标。 */
export const Arrow: ElementComponent<"arrow"> = ({ element, state }) => {
  const { props } = element;
  const stroke = props.stroke ?? "#94A3B8";
  const strokeWidth = props.strokeWidth ?? 4;
  const headLen = Math.max(12, strokeWidth * 4);
  const headW = headLen * 0.7;
  const angle = Math.atan2(props.y2 - props.y1, props.x2 - props.x1);
  const showEndHead = props.head !== "none";
  const showStartHead = props.head === "both";

  // 线段在带箭头的一端留出箭头长度。
  const endX = showEndHead ? props.x2 - Math.cos(angle) * headLen * 0.8 : props.x2;
  const endY = showEndHead ? props.y2 - Math.sin(angle) * headLen * 0.8 : props.y2;
  const startX = showStartHead ? props.x1 + Math.cos(angle) * headLen * 0.8 : props.x1;
  const startY = showStartHead ? props.y1 + Math.sin(angle) * headLen * 0.8 : props.y1;

  return (
    <g>
      <path
        d={`M ${startX} ${startY} L ${endX} ${endY}`}
        pathLength={1}
        strokeDasharray="1"
        strokeDashoffset={1 - state.draw}
        stroke={stroke}
        strokeWidth={strokeWidth * (1 + state.highlight * 0.3)}
        strokeLinecap="round"
        fill="none"
      />
      {showEndHead && state.draw > 0.97 ? <polygon points={arrowHead(props.x2, props.y2, angle, headLen, headW)} fill={stroke} /> : null}
      {showStartHead && state.draw > 0.97 ? (
        <polygon points={arrowHead(props.x1, props.y1, angle + Math.PI, headLen, headW)} fill={stroke} />
      ) : null}
      {props.label ? (
        <text
          x={(props.x1 + props.x2) / 2}
          y={(props.y1 + props.y2) / 2 - 12}
          fontSize={TYPE.body}
          fill={stroke}
          fontFamily={SANS_FONT}
          textAnchor="middle"
        >
          {props.label}
        </text>
      ) : null}
    </g>
  );
};
