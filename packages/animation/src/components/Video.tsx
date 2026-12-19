import type { ElementComponent } from "../registry";

/**
 * 视频组件（DSL type: `video`）。
 *
 * 画面本身不画在 SVG 里：SceneRenderer 把视频交给宿主注入的渲染器，画在 SVG 下方的视频层
 * （见 video.ts / video-context.tsx）。这里只画叠加在视频上方的标注文字，保持标签与其它盒状元素一致。
 */
export const VideoElement: ElementComponent<"video"> = ({ element, tokens }) => {
  const { props } = element;
  if (!props.label) return null;
  return (
    <text x={0} y={-tokens.space.labelSm} fontSize={tokens.type.caption} fill={props.color ?? tokens.color.soft} fontFamily={tokens.font.sans}>
      {props.label}
    </text>
  );
};
