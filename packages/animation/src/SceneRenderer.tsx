import { useMemo, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";
import type { Scene } from "@videomaker/scene-dsl";
import type { Point } from "./edit";
import { elementBounds, getElementComponent } from "./registry";
import { resolveAnimationAnchors } from "./anchors";
import { resolveSceneForRender } from "./layouts";
import { resolveElementState } from "./state";
import { SubtitleLayer, type SubtitleCue, type WordCue } from "./subtitles";
import { resolveTokens } from "./theme";
import { resolveSceneTokens } from "./tokens";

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
  /** 可选：edge-tts 词级时间戳，供后续动画锚点使用（当前仅透传）。 */
  narrationCues?: WordCue[];
  /** 可选（仅编辑器使用）：当前选中元素 id，绘制选框。 */
  selectedElementId?: string;
  /** 可选（仅编辑器使用）：点击元素回调。 */
  onElementClick?: (elementId: string) => void;
  /** 可选（仅编辑器使用）：拖动开始（位移超过阈值）时触发，例如暂停播放、选中元素。 */
  onElementDragStart?: (elementId: string) => void;
  /** 可选（仅编辑器使用）：拖动结束，返回相对按下位置的累计位移（画布坐标），由宿主写回 Scene。 */
  onElementDragEnd?: (elementId: string, delta: Point) => void;
}

/** 屏幕像素位移超过该值才视为拖动，避免点击时的抖动误改位置。 */
const DRAG_THRESHOLD_PX = 4;

/** 箭头命中带宽度（画布坐标）：描边本身只有几个单位，预览缩放后不足 1px，几乎点不中。 */
const ARROW_HIT_WIDTH = 32;

interface DragSession {
  elementId: string;
  pointerId: number;
  /** 按下位置：屏幕坐标用于判定阈值，画布坐标用于累计位移。 */
  startClient: Point;
  startCanvas: Point;
  /** 最新累计位移（画布坐标）。 */
  offset: Point;
  active: boolean;
}

/**
 * 把 Scene DSL 渲染为 SVG。
 * 不依赖 Remotion 或任何宿主环境——web 画布预览传入本地时间轴的 time，
 * Remotion 合成传入 frame / fps，两者得到完全一致的渲染结果。
 *
 * 设计令牌在这里统一注入：按 scene.style 解析出令牌，把元素里的令牌引用
 * （颜色、字号）换成具体值，再把令牌传给每个组件与字幕层。
 *
 * 拖动：过程中只对被拖元素施加本地偏移做预览，松手时把累计位移交给宿主一次性写回，
 * 这样一次拖动只产生一条撤销记录和一次自动保存。未传入交互回调时输出与之前完全一致。
 */
export function SceneRenderer({
  scene,
  time,
  width,
  height,
  className,
  subtitles,
  narrationCues,
  selectedElementId,
  onElementClick,
  onElementDragStart,
  onElementDragEnd,
}: SceneRendererProps) {
  // 令牌只在场景或样式预设变化时解析一次，与播放时间无关。
  const tokens = useMemo(() => resolveTokens(scene.style), [scene.style]);
  // 渲染前归一化：layout 展开 + 安全区钳制 + 令牌引用解析。服务端通常已物化，这里主要处理
  // 直接渲染 layout-only 场景的情况，并兜底修正历史绝对坐标场景。
  const effectiveScene = useMemo(
    () => resolveSceneTokens(resolveSceneForRender(scene), tokens),
    [scene, tokens],
  );
  // 词级锚点：把 at: "word:梯度" 的动画平移到真实语音时间。
  const resolvedAnimations = useMemo(
    () => resolveAnimationAnchors(effectiveScene.animations, narrationCues, effectiveScene.duration),
    [effectiveScene, narrationCues],
  );
  const { canvas } = effectiveScene;
  const interactive = typeof onElementClick === "function";
  const draggable = interactive && typeof onElementDragEnd === "function";

  const svgRef = useRef<SVGSVGElement | null>(null);
  const sessionRef = useRef<DragSession | null>(null);
  const suppressClickRef = useRef(false);
  const [dragging, setDragging] = useState<(Point & { id: string }) | null>(null);

  /** 屏幕坐标 → viewBox 画布坐标（含 preserveAspectRatio 的缩放与留白）。 */
  const toCanvasPoint = (clientX: number, clientY: number): Point | null => {
    const matrix = svgRef.current?.getScreenCTM();
    if (!matrix) return null;
    const point = new DOMPoint(clientX, clientY).matrixTransform(matrix.inverse());
    return { x: point.x, y: point.y };
  };

  const handlePointerDown = (event: ReactPointerEvent<SVGGElement>, elementId: string) => {
    // 每次新的按下都开启新的手势；不要 preventDefault，否则会阻止失焦（inspector 的 textarea 依赖 blur 应用）。
    suppressClickRef.current = false;
    const startCanvas = toCanvasPoint(event.clientX, event.clientY);
    if (!startCanvas) return;
    sessionRef.current = {
      elementId,
      pointerId: event.pointerId,
      startClient: { x: event.clientX, y: event.clientY },
      startCanvas,
      offset: { x: 0, y: 0 },
      active: false,
    };
    event.currentTarget.setPointerCapture(event.pointerId);
  };

  const handlePointerMove = (event: ReactPointerEvent<SVGGElement>) => {
    const session = sessionRef.current;
    if (!session || session.pointerId !== event.pointerId) return;
    if (!session.active) {
      const moved = Math.hypot(event.clientX - session.startClient.x, event.clientY - session.startClient.y);
      if (moved < DRAG_THRESHOLD_PX) return;
      session.active = true;
      onElementDragStart?.(session.elementId);
    }
    const current = toCanvasPoint(event.clientX, event.clientY);
    if (!current) return;
    session.offset = { x: current.x - session.startCanvas.x, y: current.y - session.startCanvas.y };
    setDragging({ id: session.elementId, ...session.offset });
  };

  const handlePointerEnd = (event: ReactPointerEvent<SVGGElement>) => {
    const session = sessionRef.current;
    if (!session || session.pointerId !== event.pointerId) return;
    sessionRef.current = null;
    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId);
    }
    // 未超过阈值的是点击：交给 onClick 处理选中切换。
    if (!session.active) return;
    // 拖动后浏览器仍会派发 click，吞掉它以免把刚拖的元素取消选中。
    suppressClickRef.current = true;
    setDragging(null);
    onElementDragEnd?.(session.elementId, session.offset);
  };

  const handleClick = (elementId: string) => {
    if (suppressClickRef.current) {
      suppressClickRef.current = false;
      return;
    }
    onElementClick?.(elementId);
  };

  return (
    <svg
      ref={svgRef}
      viewBox={`0 0 ${canvas.width} ${canvas.height}`}
      width={width}
      height={height}
      className={className}
      preserveAspectRatio="xMidYMid meet"
      xmlns="http://www.w3.org/2000/svg"
      style={{
        display: "block",
        background: canvas.background,
        userSelect: interactive ? "none" : undefined,
        touchAction: draggable ? "none" : undefined,
      }}
      onDragStart={draggable ? (event) => event.preventDefault() : undefined}
    >
      {effectiveScene.elements.map((element) => {
        const Component = getElementComponent(element.type);
        const animations = resolvedAnimations.filter((anim) => anim.target === element.id);
        const state = resolveElementState(element, animations, time);
        const bounds = elementBounds(element);
        const isDragging = dragging?.id === element.id;
        const ox = isDragging ? dragging.x : 0;
        const oy = isDragging ? dragging.y : 0;

        // 盒状元素：以中心为缩放原点；arrow 使用绝对坐标，只施加位移增量。
        const transform =
          element.type === "arrow"
            ? `translate(${state.x - element.props.x + bounds.width / 2 + ox} ${state.y - element.props.y + bounds.height / 2 + oy}) scale(${state.scale}) translate(${-bounds.width / 2} ${-bounds.height / 2})`
            : `translate(${state.x + bounds.width / 2 + ox} ${state.y + bounds.height / 2 + oy}) scale(${state.scale}) translate(${-bounds.width / 2} ${-bounds.height / 2})`;

        const selected = selectedElementId === element.id;
        const isArrow = element.type === "arrow";
        const endpoints = isArrow ? element.props : null;
        // layout 生成的元素不在原始 scene.elements 中，不能拖动落盘（语义编辑留给 slots）。
        const editable = scene.elements.some((item) => item.id === element.id);
        // 盒状元素的局部原点就是左上角；arrow 在局部坐标系里仍按画布绝对坐标绘制，选框要按包围盒定位。
        const frameX = isArrow ? bounds.x - 6 : -6;
        const frameY = isArrow ? bounds.y - 6 : -6;
        const frameWidth = bounds.width + 12;
        const frameHeight = bounds.height + 12;

        return (
          <g
            key={element.id}
            transform={transform}
            opacity={state.opacity}
            onClick={interactive ? () => handleClick(element.id) : undefined}
            onPointerDown={draggable && editable ? (event) => handlePointerDown(event, element.id) : undefined}
            onPointerMove={draggable && editable ? handlePointerMove : undefined}
            onPointerUp={draggable && editable ? handlePointerEnd : undefined}
            onPointerCancel={draggable && editable ? handlePointerEnd : undefined}
            style={interactive ? { cursor: isDragging ? "grabbing" : draggable && editable ? "grab" : "pointer" } : undefined}
          >
            {Component ? (
              <Component element={element} state={state} time={time} tokens={tokens} />
            ) : (
              // 校验阶段已拦截未知类型；此处仅作为运行时兜底，避免整帧白屏。
              <text x={tokens.space.xs} y={tokens.type.body} fontSize={tokens.type.body} fill={tokens.color.danger}>
                Unknown component: {element.type}
              </text>
            )}
            {/* 选中后整个包围盒可命中，细线 / 空心元素也能从任意位置起拖。 */}
            {draggable && editable && selected && !isArrow ? (
              <rect x={frameX} y={frameY} width={frameWidth} height={frameHeight} fill="transparent" pointerEvents="all" />
            ) : null}
            {/* 箭头：沿走向放一条透明宽命中带，点线附近即可选中 / 起拖。 */}
            {interactive && endpoints ? (
              <path
                d={`M ${endpoints.x1} ${endpoints.y1} L ${endpoints.x2} ${endpoints.y2}`}
                stroke="transparent"
                strokeWidth={ARROW_HIT_WIDTH}
                strokeLinecap="round"
                fill="none"
              />
            ) : null}
            {selected ? (
              <rect
                x={frameX}
                y={frameY}
                width={frameWidth}
                height={frameHeight}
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
      {subtitles ? <SubtitleLayer cues={subtitles} time={time} width={canvas.width} height={canvas.height} tokens={tokens} /> : null}
    </svg>
  );
}
