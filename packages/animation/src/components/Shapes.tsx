import type { ElementComponent } from "../registry";
import { MultilineText } from "../draw";

/** 检测框 / 矩形区域组件（DSL type: `bounding_box`）。 */
export const BoundingBox: ElementComponent<"bounding_box"> = ({ element, state, tokens }) => {
  const { props } = element;
  const stroke = props.stroke ?? tokens.color.primary;
  const strokeWidth = props.strokeWidth ?? tokens.stroke.thick;

  return (
    <g>
      <rect
        x={0}
        y={0}
        width={props.width}
        height={props.height}
        rx={tokens.radius.box}
        fill={props.fill ?? "none"}
        stroke={stroke}
        strokeWidth={strokeWidth * (1 + state.highlight * 0.5)}
        strokeOpacity={0.6 + state.highlight * 0.4}
      />
      {props.label ? (
        <text x={0} y={-tokens.space.labelSm} fontSize={Math.max(tokens.type.tick, strokeWidth * 6)} fill={stroke} fontFamily={tokens.font.sans}>
          {props.label}
        </text>
      ) : null}
    </g>
  );
};

/** 矩形 / 圆形 / 椭圆组件（DSL type: `shape`）。 */
export const Shape: ElementComponent<"shape"> = ({ element, state, tokens }) => {
  const { props } = element;
  const stroke = props.stroke ?? tokens.color.blue;
  const strokeWidth = props.strokeWidth ?? tokens.stroke.thick;
  const common = {
    fill: props.fill ?? "none",
    stroke,
    strokeWidth: strokeWidth * (1 + state.highlight * 0.5),
    strokeOpacity: 0.7 + state.highlight * 0.3,
  };

  switch (props.shape) {
    case "circle":
      return <circle cx={props.width / 2} cy={props.height / 2} r={Math.min(props.width, props.height) / 2} {...common} />;
    case "ellipse":
      return <ellipse cx={props.width / 2} cy={props.height / 2} rx={props.width / 2} ry={props.height / 2} {...common} />;
    default:
      return <rect x={0} y={0} width={props.width} height={props.height} rx={props.radius ?? tokens.radius.tile} {...common} />;
  }
};
