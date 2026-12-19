import type { ElementComponent } from "../registry";
import { SANS_FONT } from "../draw";
import { TYPE } from "../theme";

/** 图片组件（DSL type: `image`），src 为绝对 URL。 */
export const ImageElement: ElementComponent<"image"> = ({ element }) => {
  const { props } = element;
  return (
    <g>
      <rect x={0} y={0} width={props.width} height={props.height} rx={props.radius ?? 8} fill={props.fill ?? "#1F2937"} stroke={props.stroke ?? "none"} strokeWidth={props.strokeWidth ?? 0} />
      <image
        href={props.src}
        x={0}
        y={0}
        width={props.width}
        height={props.height}
        preserveAspectRatio={props.fit === "cover" ? "xMidYMid slice" : "xMidYMid meet"}
      />
      {props.label ? (
        <text x={0} y={-12} fontSize={TYPE.caption} fill={props.color ?? "#E5E7EB"} fontFamily={SANS_FONT}>
          {props.label}
        </text>
      ) : null}
    </g>
  );
};
