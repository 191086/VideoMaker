import type { Scene } from "@videomaker/scene-dsl";
import { elementBounds, getElementComponent } from "./registry";
import { resolveElementState } from "./state";
import { SubtitleLayer, type SubtitleCue } from "./subtitles";

export interface SceneRendererProps {
  scene: Scene;
  /** 当前播放时间（秒）。预览与成片渲染共用同一时间轴语义。 */
  time: number;
  /** 可选：覆盖输出尺寸（CSS 尺寸）；缺省时按 viewBox 自适应容器宽度。 */
  width?: number | string;
  height?: number | string;
  className?: string;
  /** 可选：字幕条目，渲染在底部安全区。 */
  subtitles?: SubtitleCue[];
  /** 可选（仅编辑器使用）：当前选中元素 id，绘制选框。 */
  selectedElementId?: string;
  /** 可选（仅编辑器使用）：点击元素回调。 */
  onElementClick?: (elementId: string) => void;
}

/**
 * 把 Scene DSL 渲染为 SVG。
 * 不依赖 Remotion 或任何宿主环境——web 画布预览传入本地时间轴的 time，
 * Remotion 合成传入 frame / fps，两者得到完全一致的渲染结果。
 */
export function SceneRenderer({
  scene,
  time,
  width,
  height,
  className,
  subtitles,
  selectedElementId,
  onElementClick,
}: SceneRendererProps) {
  const { canvas } = scene;
  const interactive = typeof onElementClick === "function";

  return (
    <svg
      viewBox={`0 0 ${canvas.width} ${canvas.height}`}
      width={width}
      height={height}
      className={className}
      preserveAspectRatio="xMidYMid meet"
      xmlns="http://www.w3.org/2000/svg"
      style={{ display: "block", background: canvas.background }}
    >
      {scene.elements.map((element) => {
        const Component = getElementComponent(element.type);
        const animations = scene.animations.filter((anim) => anim.target === element.id);
        const state = resolveElementState(element, animations, time);
        const bounds = elementBounds(element);

        // 盒状元素：以中心为缩放原点；arrow 使用绝对坐标，只施加位移增量。
        const transform =
          element.type === "arrow"
            ? `translate(${state.x - element.props.x + bounds.width / 2} ${state.y - element.props.y + bounds.height / 2}) scale(${state.scale}) translate(${-bounds.width / 2} ${-bounds.height / 2})`
            : `translate(${state.x + bounds.width / 2} ${state.y + bounds.height / 2}) scale(${state.scale}) translate(${-bounds.width / 2} ${-bounds.height / 2})`;

        return (
          <g
            key={element.id}
            transform={transform}
            opacity={state.opacity}
            onClick={interactive ? () => onElementClick(element.id) : undefined}
            style={interactive ? { cursor: "pointer" } : undefined}
          >
            {Component ? (
              <Component element={element} state={state} time={time} />
            ) : (
              // 校验阶段已拦截未知类型；此处仅作为运行时兜底，避免整帧白屏。
              <text x={8} y={32} fontSize={28} fill="#EF4444">
                Unknown component: {element.type}
              </text>
            )}
            {selectedElementId === element.id ? (
              <rect
                x={-6}
                y={-6}
                width={bounds.width + 12}
                height={bounds.height + 12}
                fill="none"
                stroke="#6366F1"
                strokeWidth={2}
                strokeDasharray="8 6"
                vectorEffect="non-scaling-stroke"
                pointerEvents="none"
              />
            ) : null}
          </g>
        );
      })}
      {subtitles ? <SubtitleLayer cues={subtitles} time={time} width={canvas.width} height={canvas.height} /> : null}
    </svg>
  );
}
