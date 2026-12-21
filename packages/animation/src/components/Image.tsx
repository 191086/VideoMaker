import { useId } from "react";
import type { ElementComponent } from "../registry";
import { fitFontSize, measureTextWidth } from "../draw";
import { annotationBox, imageContentBox, labelPosition } from "../image-fit";
import { clamp01 } from "../timing";

/**
 * 图片组件（DSL type: `image`），src 为 `media://` 引用（素材库）或绝对 URL，由宿主经 resolveMediaSrc 解析。
 * 图上标注（`annotations`）按图片实际显示的画面定位，可以按时间逐条出现。
 */
export const ImageElement: ElementComponent<"image"> = ({ element, time, tokens }) => {
  const { props } = element;
  // React 的 useId 可能带冒号等字符，裁剪 id 只保留安全字符。
  const clipId = useId().replace(/[^a-zA-Z0-9_-]/g, "");
  const radius = props.radius ?? tokens.radius.tile;
  const annotations = props.annotations ?? [];
  // cover 的画面比元素盒大，裁到圆角框内（否则会盖住旁边的内容）；
  // contain 的画面本来就在盒里，不加裁剪，历史场景的渲染保持不变。
  const clipped = props.fit === "cover";
  // 标注按画面定位：给出 aspectRatio 时用它算出画面在盒里的位置，否则当作图片铺满元素盒。
  const content = annotations.length > 0 ? imageContentBox(props.width, props.height, props.fit, props.aspectRatio) : null;
  const annotationFont = Math.max(tokens.type.caption, Math.min(tokens.type.label, Math.round(props.width * 0.04)));
  // 点标记的直径。
  const marker = tokens.stroke.heavy * 4;
  const padX = tokens.space.labelXs;

  return (
    <g>
      {clipped ? (
        <defs>
          <clipPath id={clipId}>
            <rect x={0} y={0} width={props.width} height={props.height} rx={radius} />
          </clipPath>
        </defs>
      ) : null}
      <rect x={0} y={0} width={props.width} height={props.height} rx={radius} fill={props.fill ?? tokens.color.panel} stroke={props.stroke ?? "none"} strokeWidth={props.strokeWidth ?? 0} />
      <image
        href={props.src}
        x={0}
        y={0}
        width={props.width}
        height={props.height}
        preserveAspectRatio={props.fit === "cover" ? "xMidYMid slice" : "xMidYMid meet"}
        clipPath={clipped ? `url(#${clipId})` : undefined}
      />
      {content
        ? annotations.map((item, index) => {
            // 没写 at 的标注随图片一起出现；写了的在场景的第 at 秒淡入。
            const opacity = item.at === undefined ? 1 : clamp01((time - item.at) / tokens.duration.short);
            if (opacity <= 0) return null;
            const box = annotationBox(item, content, marker);
            const font = fitFontSize(item.text, props.width - padX * 4, annotationFont);
            const pill = { width: measureTextWidth(item.text, font) + padX * 2, height: font * tokens.lineHeight.loose };
            const position = labelPosition(box, pill.width, pill.height, tokens.space.labelXs, props.width);
            return (
              <g key={index} opacity={opacity}>
                {box.point ? (
                  <>
                    <circle cx={box.x + box.width / 2} cy={box.y + box.height / 2} r={box.width / 2} fill="none" stroke={tokens.color.warmLight} strokeWidth={tokens.stroke.medium} />
                    <circle cx={box.x + box.width / 2} cy={box.y + box.height / 2} r={tokens.stroke.thin} fill={tokens.color.warmLight} />
                  </>
                ) : (
                  <rect x={box.x} y={box.y} width={box.width} height={box.height} rx={tokens.radius.rule} fill={tokens.color.warmLight} fillOpacity={0.12} stroke={tokens.color.warmLight} strokeWidth={tokens.stroke.medium} />
                )}
                <rect x={position.x} y={position.y} width={pill.width} height={pill.height} rx={tokens.radius.chip} fill={tokens.color.background} fillOpacity={0.86} />
                <text
                  x={position.x + padX}
                  y={position.y + pill.height / 2 + font * 0.35}
                  fontSize={font}
                  fill={tokens.color.text}
                  fontFamily={tokens.font.sans}
                  fontWeight={tokens.weight.medium}
                >
                  {item.text}
                </text>
              </g>
            );
          })
        : null}
      {props.label ? (
        <text x={0} y={-tokens.space.labelSm} fontSize={tokens.type.caption} fill={props.color ?? tokens.color.soft} fontFamily={tokens.font.sans}>
          {props.label}
        </text>
      ) : null}
    </g>
  );
};
