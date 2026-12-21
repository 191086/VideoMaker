import { useMemo, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";
import type { Scene, SceneAnimation, SceneElement } from "@videomaker/scene-dsl";
import { RESIZE_CURSORS, resizeFromCorner, type Corner, type ElementBox, type Point } from "./edit";
import { elementBounds, getElementComponent } from "./registry";
import { resolveAnimationAnchors } from "./anchors";
import { resolveSceneForRender } from "./layouts";
import { applyMotionOverrides, cameraSubtitleTransform, resolveCameraView, viewBoxOf } from "./motion";
import { resolveElementState } from "./state";
import { SubtitleLayer, type SubtitleCue, type WordCue } from "./subtitles";
import type { SubtitleStyle } from "./subtitle-style";
import { resolveTokens } from "./theme";
import { resolveSceneTokens } from "./tokens";
import {
  HtmlVideo,
  VideoTimeContext,
  type VideoRenderer,
  type VideoSource,
  type VideoTime,
} from "./video-context";
import { resolveSceneMedia, videoOverlayBox } from "./video";

export interface SceneRendererProps {
  scene: Scene;
  /** 当前播放时间（秒）。预览与成片渲染共用同一时间轴语义。 */
  time: number;
  /** 可选（仅预览使用）：场景时间是否在推进。HTML video 据此决定播放还是停在当前帧；成片由 Remotion 逐帧提取，不受影响。 */
  playing?: boolean;
  /** 可选：覆盖输出尺寸（CSS 尺寸）；缺省时按 viewBox 自适应容器宽度。 */
  width?: number | string;
  height?: number | string;
  className?: string;
  /** 可选：字幕条目，渲染在底部安全区。 */
  subtitles?: SubtitleCue[];
  /** 可选：edge-tts 词级时间戳，供后续动画锚点使用（当前仅透传）。 */
  narrationCues?: WordCue[];
  /** 项目级字幕样式（PRD §5.7.2）；缺省与原有渲染一致。 */
  subtitleStyle?: SubtitleStyle;
  /** 可选（仅编辑器使用）：当前选中元素 id，绘制选框。 */
  selectedElementId?: string;
  /** 可选（仅编辑器使用）：点击元素回调。 */
  onElementClick?: (elementId: string) => void;
  /** 可选（仅编辑器使用）：拖动开始（位移超过阈值）时触发，例如暂停播放、选中元素。 */
  onElementDragStart?: (elementId: string) => void;
  /** 可选（仅编辑器使用）：拖动结束，返回相对按下位置的累计位移（画布坐标），由宿主写回 Scene。 */
  onElementDragEnd?: (elementId: string, delta: Point) => void;
  /**
   * 可选（仅编辑器使用）：拖动选中元素的角柄缩放，松手时返回新的位置与尺寸（画布坐标）。
   * 按住 Shift 锁定原宽高比；缩放开始时同样触发 onElementDragStart。
   */
  onElementResizeEnd?: (elementId: string, box: ElementBox) => void;
  /**
   * 可选：视频渲染器。场景含 video 元素时使用；缺省为 HTML video（画布预览）。
   * Remotion 成片传入基于 OffthreadVideo 的实现，保证逐帧确定性。
   */
  videoRenderer?: VideoRenderer;
  /** 可选：把 video / image 的 src 解析成宿主可用的地址（例如 `media://key` → 预览地址）。 */
  resolveMediaSrc?: (src: string) => string;
}

/** 屏幕像素位移超过该值才视为拖动，避免点击时的抖动误改位置。 */
const DRAG_THRESHOLD_PX = 4;

/**
 * 作用于单个元素的动画：按 target 过滤，并排除运动基元——track / morph 的结果
 * 已经在渲染前合并进元素 props（motion.ts），camera 不指向任何元素。
 */
function elementAnimations(animations: SceneAnimation[], elementId: string): SceneAnimation[] {
  return animations.filter(
    (anim) => anim.target === elementId && anim.type !== "track" && anim.type !== "morph",
  );
}

/** 箭头命中带宽度（画布坐标）：描边本身只有几个单位，预览缩放后不足 1px，几乎点不中。 */
const ARROW_HIT_WIDTH = 32;

/** 缩放角柄的边长（画布坐标）：适配窗口时约 14px，画布放大后跟着变大。 */
const RESIZE_HANDLE = 36;

const RESIZE_CORNERS: Corner[] = ["nw", "ne", "sw", "se"];

/**
 * 在时间轴 Provider 之下调用注入的渲染器。
 * 渲染器可以是带 hooks 的组件（默认的 HtmlVideo 就在这里读 VideoTimeContext）：直接在 SceneRenderer
 * 里调用会让它的 hooks 落到 SceneRenderer 自己的 fiber 上——那在 Provider 之上，读到的永远是默认时间 0。
 */
function VideoLayer({ renderer, source }: { renderer: VideoRenderer; source: VideoSource }) {
  return renderer(source);
}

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

interface ResizeSession {
  elementId: string;
  pointerId: number;
  corner: Corner;
  startCanvas: Point;
  /** 按下时元素的盒子（画布坐标）。 */
  box: ElementBox;
}

/** 把实时的盒子套到元素上渲染（缩放过程中对面角不动，内容按新尺寸重排）。保留传入的元素类型（含令牌已解析的形态）。 */
function withBox<E extends SceneElement>(element: E, box: ElementBox): E {
  return { ...element, props: { ...element.props, x: box.x, y: box.y, width: box.width, height: box.height } } as E;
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
  playing = false,
  width,
  height,
  className,
  subtitles,
  narrationCues,
  subtitleStyle,
  selectedElementId,
  onElementClick,
  onElementDragStart,
  onElementDragEnd,
  onElementResizeEnd,
  videoRenderer = HtmlVideo,
  resolveMediaSrc,
}: SceneRendererProps) {
  // 令牌只在场景或样式预设变化时解析一次，与播放时间无关。
  // 画布决定画幅：安全区、分区与布局原型的几何跟着切换（竖屏 9:16 / 横屏 16:9）。
  const { width: canvasWidth, height: canvasHeight } = scene.canvas;
  const tokens = useMemo(
    () => resolveTokens(scene.style, { width: canvasWidth, height: canvasHeight }),
    [scene.style, canvasWidth, canvasHeight],
  );
  // 渲染前归一化：layout 展开 + 安全区钳制 + 令牌引用解析 + 媒体地址解析。服务端通常已物化，这里主要处理
  // 直接渲染 layout-only 场景的情况，并兜底修正历史绝对坐标场景。
  const effectiveScene = useMemo(
    () => resolveSceneMedia(resolveSceneTokens(resolveSceneForRender(scene), tokens), resolveMediaSrc),
    [scene, tokens, resolveMediaSrc],
  );
  // 词级锚点：把 at: "word:梯度" 的动画平移到真实语音时间。
  const resolvedAnimations = useMemo(
    () => resolveAnimationAnchors(effectiveScene.animations, narrationCues, effectiveScene.duration),
    [effectiveScene, narrationCues],
  );
  const { canvas } = effectiveScene;
  // 运动基元（PRD §5.3.8）：track / morph 在渲染前合并进元素 props（组件实现无感知），
  // camera 算出当前视窗（viewBox）；没有这些基元时两个值与原渲染完全一致。
  const motionElements = useMemo(
    () => applyMotionOverrides(effectiveScene.elements, resolvedAnimations, time),
    [effectiveScene, resolvedAnimations, time],
  );
  const cameraView = useMemo(
    () => resolveCameraView(resolvedAnimations, canvas, time),
    [resolvedAnimations, canvas, time],
  );
  const viewBox = viewBoxOf(cameraView, canvas);
  const subtitleTransform = cameraSubtitleTransform(cameraView, canvas);
  const interactive = typeof onElementClick === "function";
  const draggable = interactive && typeof onElementDragEnd === "function";
  const resizable = interactive && typeof onElementResizeEnd === "function";
  // 场景里的 video 元素：画面画在 SVG 下方的视频层，位置随各自的动画状态变化。
  const videoLayers = motionElements.flatMap((element) => {
    // 没有 src 的 video（待渲染的 manim 片段）由 SVG 里的占位面板表示，不进视频层。
    if (element.type !== "video" || !element.props.src) return [];
    const animations = elementAnimations(resolvedAnimations, element.id);
    return [{ key: element.id, element, state: resolveElementState(element, animations, time) }];
  });
  const hasVideo = videoLayers.length > 0;
  const videoTime = useMemo<VideoTime>(() => ({ time, playing }), [time, playing]);

  const svgRef = useRef<SVGSVGElement | null>(null);
  const sessionRef = useRef<DragSession | null>(null);
  const suppressClickRef = useRef(false);
  const [dragging, setDragging] = useState<(Point & { id: string }) | null>(null);
  // 角柄缩放：过程中只改本地预览，松手时把最终盒子交给宿主写回（一次缩放 = 一条撤销记录）。
  const resizeRef = useRef<ResizeSession | null>(null);
  const resizeBoxRef = useRef<ElementBox | null>(null);
  const [resizing, setResizing] = useState<(ElementBox & { id: string }) | null>(null);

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

  const handleResizeStart = (event: ReactPointerEvent<SVGRectElement>, elementId: string, corner: Corner, box: ElementBox) => {
    // 角柄在元素的分组里：不再让分组把它当成一次拖动或点击。
    event.stopPropagation();
    suppressClickRef.current = true;
    const startCanvas = toCanvasPoint(event.clientX, event.clientY);
    if (!startCanvas) return;
    resizeRef.current = { elementId, pointerId: event.pointerId, corner, startCanvas, box };
    resizeBoxRef.current = null;
    event.currentTarget.setPointerCapture(event.pointerId);
    onElementDragStart?.(elementId);
  };

  const handleResizeMove = (event: ReactPointerEvent<SVGRectElement>) => {
    const session = resizeRef.current;
    if (!session || session.pointerId !== event.pointerId) return;
    const current = toCanvasPoint(event.clientX, event.clientY);
    if (!current) return;
    const box = resizeFromCorner(
      session.box,
      session.corner,
      { x: current.x - session.startCanvas.x, y: current.y - session.startCanvas.y },
      event.shiftKey,
    );
    resizeBoxRef.current = box;
    setResizing({ id: session.elementId, ...box });
  };

  const handleResizeEnd = (event: ReactPointerEvent<SVGRectElement>) => {
    const session = resizeRef.current;
    if (!session || session.pointerId !== event.pointerId) return;
    resizeRef.current = null;
    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId);
    }
    // 松手后浏览器仍会派发 click，吞掉它以免把刚缩放的元素取消选中。
    suppressClickRef.current = true;
    setResizing(null);
    const box = resizeBoxRef.current;
    if (box) onElementResizeEnd?.(session.elementId, box);
  };

  const svg = (
    <svg
      ref={svgRef}
      viewBox={viewBox ?? `0 0 ${canvas.width} ${canvas.height}`}
      width={hasVideo ? "100%" : width}
      height={hasVideo ? "100%" : height}
      className={hasVideo ? undefined : className}
      preserveAspectRatio="xMidYMid meet"
      xmlns="http://www.w3.org/2000/svg"
      style={{
        display: "block",
        // 有视频层时背景画在外层容器上，SVG 保持透明，视频才能透出来；
        // 同时让 SVG 成为定位元素：绝对定位的视频层 otherwise 会盖在非定位的 SVG 上（CSS 绘制顺序）。
        position: hasVideo ? "relative" : undefined,
        background: hasVideo ? "transparent" : canvas.background,
        userSelect: interactive ? "none" : undefined,
        touchAction: draggable ? "none" : undefined,
      }}
      onDragStart={draggable ? (event) => event.preventDefault() : undefined}
    >
      {motionElements.map((element) => {
        const Component = getElementComponent(element.type);
        const animations = elementAnimations(resolvedAnimations, element.id);
        const state = resolveElementState(element, animations, time);
        // 正在缩放的元素按实时的盒子渲染与定位，角柄也跟着新盒子走。
        const liveBox = element.type !== "arrow" && resizing?.id === element.id ? resizing : null;
        const bounds = liveBox ?? elementBounds(element);
        const isDragging = dragging?.id === element.id;
        const ox = isDragging ? dragging.x : 0;
        const oy = isDragging ? dragging.y : 0;
        const originX = liveBox ? liveBox.x : state.x;
        const originY = liveBox ? liveBox.y : state.y;

        // 盒状元素：以中心为缩放原点；arrow 使用绝对坐标，只施加位移增量。
        const transform =
          element.type === "arrow"
            ? `translate(${state.x - element.props.x + bounds.width / 2 + ox} ${state.y - element.props.y + bounds.height / 2 + oy}) scale(${state.scale}) translate(${-bounds.width / 2} ${-bounds.height / 2})`
            : `translate(${originX + bounds.width / 2 + ox} ${originY + bounds.height / 2 + oy}) scale(${state.scale}) translate(${-bounds.width / 2} ${-bounds.height / 2})`;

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
              <Component element={liveBox ? withBox(element, liveBox) : element} state={state} time={time} tokens={tokens} />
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
            {/* 视频的画面在 SVG 下方的那一层，SVG 里没有可命中的图形：给一个透明矩形，点击 / 拖动才落得到元素上。 */}
            {draggable && editable && element.type === "video" ? (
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
            {/* 四角的缩放手柄：只在编辑器里、元素可落盘时出现。 */}
            {resizable && editable && selected && !isArrow
              ? RESIZE_CORNERS.map((corner) => {
                  const hx = corner === "nw" || corner === "sw" ? frameX : frameX + frameWidth;
                  const hy = corner === "nw" || corner === "ne" ? frameY : frameY + frameHeight;
                  return (
                    <rect
                      key={corner}
                      x={hx - RESIZE_HANDLE / 2}
                      y={hy - RESIZE_HANDLE / 2}
                      width={RESIZE_HANDLE}
                      height={RESIZE_HANDLE}
                      rx={RESIZE_HANDLE / 4}
                      fill="#6366F1"
                      stroke="#ffffff"
                      strokeWidth={2}
                      vectorEffect="non-scaling-stroke"
                      style={{ cursor: RESIZE_CURSORS[corner] }}
                      onPointerDown={(event) =>
                        handleResizeStart(event, element.id, corner, { x: bounds.x, y: bounds.y, width: bounds.width, height: bounds.height })
                      }
                      onPointerMove={handleResizeMove}
                      onPointerUp={handleResizeEnd}
                      onPointerCancel={handleResizeEnd}
                    />
                  );
                })
              : null}
          </g>
        );
      })}
      {subtitles ? (
        <g transform={subtitleTransform}>
          <SubtitleLayer
            cues={subtitles}
            time={time}
            width={canvas.width}
            height={canvas.height}
            tokens={tokens}
            style={subtitleStyle}
          />
        </g>
      ) : null}
    </svg>
  );

  if (!hasVideo) return svg;

  // 视频层在 SVG 下方：视频在画面最底层，其它元素（标注、检测框、文字）叠加在它上方。
  // 外层容器锁定画布比例，SVG 才不会因 preserveAspectRatio 留白而与视频层错位。
  return (
    <VideoTimeContext.Provider value={videoTime}>
      <div
        className={className}
        style={{
          position: "relative",
          display: "block",
          width,
          height,
          maxWidth: "100%",
          aspectRatio: `${canvas.width} / ${canvas.height}`,
          background: canvas.background,
          overflow: "hidden",
          userSelect: interactive ? "none" : undefined,
          touchAction: draggable ? "none" : undefined,
        }}
        onDragStart={draggable ? (event) => event.preventDefault() : undefined}
      >
        {videoLayers.map(({ key, element, state }) => {
          const box = videoOverlayBox(element, state, canvas, cameraView);
          const { props } = element;
          return (
            <div
              key={key}
              style={{
                position: "absolute",
                left: box.left,
                top: box.top,
                width: box.width,
                height: box.height,
                transform: box.transform,
                transformOrigin: "center",
                opacity: box.opacity,
                borderRadius: props.radius ?? tokens.radius.tile,
                border: props.stroke ? `${props.strokeWidth ?? tokens.stroke.thin}px solid ${props.stroke}` : undefined,
                overflow: "hidden",
                // 视频层不接收指针事件：点击与拖动交给 SVG 里的透明命中矩形，宿主的选中逻辑不变。
                pointerEvents: "none",
              }}
            >
              <VideoLayer
                renderer={videoRenderer}
                source={{ src: props.src ?? "", fit: props.fit ?? "contain", startAt: props.startAt ?? 0 }}
              />
            </div>
          );
        })}
        {svg}
      </div>
    </VideoTimeContext.Provider>
  );
}
