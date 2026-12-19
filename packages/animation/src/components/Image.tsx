import type { ElementComponent } from "../registry";

/** 图片组件（DSL type: `image`），src 为 `media://` 引用（素材库）或绝对 URL，由宿主经 resolveMediaSrc 解析。 */
export const ImageElement: ElementComponent<"image"> = ({ element, tokens }) => {
  const { props } = element;
  return (
    <g>
      <rect x={0} y={0} width={props.width} height={props.height} rx={props.radius ?? tokens.radius.tile} fill={props.fill ?? tokens.color.panel} stroke={props.stroke ?? "none"} strokeWidth={props.strokeWidth ?? 0} />
      <image
        href={props.src}
        x={0}
        y={0}
        width={props.width}
        height={props.height}
        preserveAspectRatio={props.fit === "cover" ? "xMidYMid slice" : "xMidYMid meet"}
      />
      {props.label ? (
        <text x={0} y={-tokens.space.labelSm} fontSize={tokens.type.caption} fill={props.color ?? tokens.color.soft} fontFamily={tokens.font.sans}>
          {props.label}
        </text>
      ) : null}
    </g>
  );
};
