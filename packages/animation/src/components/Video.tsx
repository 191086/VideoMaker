import type { ElementComponent } from "../registry";
import { MultilineText } from "../draw";

/**
 * 视频组件（DSL type: `video`）。
 *
 * 画面本身不画在 SVG 里：SceneRenderer 把视频交给宿主注入的渲染器，画在 SVG 下方的视频层
 * （见 video.ts / video-context.tsx）。这里只画叠加在视频上方的标注文字，保持标签与其它盒状元素一致。
 */
export const VideoElement: ElementComponent<"video"> = ({ element, tokens }) => {
  const { props } = element;
  if (props.src) {
    if (!props.label) return null;
    return (
      <text x={0} y={-tokens.space.labelSm} fontSize={tokens.type.caption} fill={props.color ?? tokens.color.soft} fontFamily={tokens.font.sans}>
        {props.label}
      </text>
    );
  }
  // 还没有 src：带 manim 的片段尚未渲染（或渲染失败）。视频层没有东西可画，这里用占位面板
  // 保住元素的位置与可点击性，并说明原因；manim 参数留在元素上，渲染成功后即被真实画面替换。
  const fontSize = tokens.type.body;
  return (
    <g>
      <rect
        x={0}
        y={0}
        width={props.width}
        height={props.height}
        rx={props.radius ?? tokens.radius.tile}
        fill={props.fill ?? tokens.color.inset}
        stroke={props.stroke ?? tokens.color.border}
        strokeWidth={props.strokeWidth ?? tokens.stroke.thin}
        strokeDasharray={`${tokens.stroke.heavy * 4} ${tokens.stroke.heavy * 3}`}
      />
      <MultilineText
        x={props.width / 2}
        y={props.height / 2 + fontSize * 0.35}
        text={props.manim ? "动画片段尚未渲染" : "视频地址缺失"}
        fontSize={fontSize}
        maxWidth={props.width * 0.8}
        fill={props.color ?? tokens.color.muted}
        fontFamily={tokens.font.sans}
        textAnchor="middle"
      />
    </g>
  );
};
