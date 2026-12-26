"use client";

import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type Dispatch, type SetStateAction } from "react";
import { SceneEntrance, SceneRenderer, isMediaRef, loadLatexFonts, mediaKeyOf, sampleScene, sceneUsesLatex, type ElementBox, type Point, type SubtitleStyle } from "@videomaker/animation";
import { DESIGN_TOKENS } from "@videomaker/scene-dsl";
import { API_BASE, api } from "@/lib/api";
import { bgmSourceTime, musicVolumeAt, type MusicData } from "@/lib/music";
import { guideRect } from "@/lib/safe-areas";
import { useSettings } from "@/lib/settings";
import { MAX_ZOOM, MIN_ZOOM, anchoredScroll, fitScale, stepZoom, wheelZoom } from "@/lib/zoom";
import type { Shot } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Icon } from "@/components/icon";
import { iconButton } from "@/components/ui";
import { Timeline } from "./timeline";

interface ScenePlayerProps {
  shot: Shot | null;
  /** 项目的画布（由输出比例决定）：没有选中分镜时，预览框按它的大小占位。 */
  canvas?: { width: number; height: number };
  /** 项目级字幕样式（PRD §5.7.2）；不传走缺省渲染。 */
  subtitleStyle?: SubtitleStyle;
  /** 项目级背景音乐（PRD §5.7.3）：预览按成片同一组参数叠加播放。 */
  music?: MusicData | null;
  /** 音乐轨的总长（全部分镜时长）与点击音乐轨的回调（打开音乐设置）。 */
  projectDuration?: number;
  onOpenMusic?: () => void;
  selectedElementId: string | null;
  onSelectElement: (id: string) => void;
  /** 拖动开始（位移已超过阈值）：用于让宿主选中被拖元素。 */
  onDragStartElement?: (id: string) => void;
  /** 拖动结束：提交累计位移（画布坐标）。 */
  onDragElement: (id: string, delta: Point) => void;
  /** 拖动角柄缩放结束：提交新的位置与尺寸（画布坐标）。 */
  onResizeElement?: (id: string, box: ElementBox) => void;
  /** AI 任务进行中画布只读（设计 §7）：拖动与角柄缩放停用，点选浏览保留。 */
  editable?: boolean;
  /** AI 任务进行中背景音乐入口禁用（owner 决策⑤）：时间轴音乐轨按钮停用。 */
  musicLocked?: boolean;
}

interface PlayerProps extends ScenePlayerProps {
  guides: boolean;
  onToggleGuides: () => void;
  /** null = 适应窗口；其余是相对适应尺寸的倍率。 */
  zoom: number | null;
  onZoom: Dispatch<SetStateAction<number | null>>;
  tracksOpen: boolean;
  onToggleTracks: () => void;
}

const FALLBACK_SCENE = sampleScene;

/** 预览区的内边距（与下方 p-4 一致）：量可用尺寸、算滚轮缩放的锚点时都要去掉它。 */
const VIEWPORT_PADDING = 16;

interface ZoomAnchor {
  offset: { x: number; y: number };
  scroll: { left: number; top: number };
  previous: number;
}

/** 画布预览与本地时间轴。与 Remotion 成片共用 SceneRenderer 与字幕层。 */
export function ScenePlayer(props: ScenePlayerProps) {
  const { settings } = useSettings();
  // null = 跟随工作区设置；用户在播放器里切换后以本次选择为准。放在外层，切分镜不重置。
  const [guidesOverride, setGuidesOverride] = useState<boolean | null>(null);
  const guides = guidesOverride ?? settings.safeArea;
  // null = 适应窗口（100%）；其余倍率都相对适应尺寸。同样放在外层：切分镜时保留用户放大的状态。
  const [zoom, setZoom] = useState<number | null>(null);
  // 时间轴的轨道可以收起，给画布让出空间；切分镜时保留。
  const [tracksOpen, setTracksOpen] = useState(true);
  // 以分镜 id 作为 key 重挂载，切换分镜时时间轴自然归零。
  return (
    <PlayerInner
      key={props.shot?.id ?? "none"}
      {...props}
      guides={guides}
      onToggleGuides={() => setGuidesOverride(!guides)}
      zoom={zoom}
      onZoom={setZoom}
      tracksOpen={tracksOpen}
      onToggleTracks={() => setTracksOpen((open) => !open)}
    />
  );
}

/**
 * 平台 UI 遮挡区与安全边距参考线：仅预览用，不进成片。
 * 竖屏：顶部 12% 为状态栏 / 标题区，底部与字幕层下沿对齐。
 * 横屏：没有平台 UI 遮挡，画出令牌里这个画幅的安全区（虚线框）与字幕区（阴影）。
 */
function SafeAreaGuides({ width, height }: { width: number; height: number }) {
  const { settings } = useSettings();
  const mid = width / 2;
  // 安全区预设（PRD §7.3）：遮挡阴影画在 top 之上与 bottom 之下，虚线框是安全框。
  const ratios = guideRect({ width, height }, settings.safeAreaPreset, settings.safeAreaCustom);
  const top = height * ratios.top;
  const bottom = height * ratios.bottom;
  const insetX = width * ratios.left;
  const insetY = width * ratios.right;
  return (
    <svg viewBox={`0 0 ${width} ${height}`} className="pointer-events-none absolute inset-0 h-full w-full" aria-hidden="true">
      <g fill="#ffffff" fillOpacity={0.08}>
        <rect x={0} y={0} width={width} height={top} />
        <rect x={0} y={bottom} width={width} height={height - bottom} />
      </g>
      <g fill="none" stroke="#ffffff" strokeOpacity={0.7} strokeWidth={1.5}>
        <rect
          x={insetX}
          y={top}
          width={width - insetX - insetY}
          height={bottom - top}
          strokeDasharray="24 16"
          vectorEffect="non-scaling-stroke"
        />
        <path d={`M${mid} ${height / 2 - 48}v96M${mid - 48} ${height / 2}h96`} vectorEffect="non-scaling-stroke" />
      </g>
    </svg>
  );
}

/** 把画面时间轴的位置同步到配音音频；音频未加载完或比画面短时，钳在音频末尾之前。 */
function syncAudioTime(audio: HTMLAudioElement, time: number) {
  if (!audio.duration || !Number.isFinite(audio.duration)) return;
  audio.currentTime = Math.min(time, Math.max(audio.duration - 0.01, 0));
}

/** 把 BGM 对齐到视频时间轴上的位置（裁剪段内取模循环）。 */
function syncBgmTime(bgm: HTMLAudioElement, time: number, music: MusicData, sourceDuration: number) {
  bgm.currentTime = bgmSourceTime(time, music, sourceDuration);
}

function PlayerInner({ shot, canvas, subtitleStyle, music, projectDuration, onOpenMusic, selectedElementId, onSelectElement, onDragStartElement, onDragElement, onResizeElement, editable = true, musicLocked = false, guides, onToggleGuides, zoom, onZoom, tracksOpen, onToggleTracks }: PlayerProps) {
  // 没有选中分镜时用示例场景占位；画布换成项目的（横屏项目的占位框也是横的）。
  const fallback = useMemo(
    () => (canvas ? { ...FALLBACK_SCENE, canvas: { ...canvas, background: FALLBACK_SCENE.canvas.background } } : FALLBACK_SCENE),
    [canvas],
  );
  const scene = shot?.scene ?? fallback;
  const duration = shot?.scene ? shot.scene.duration : 0;
  // 画布缩放：先量出预览区能给出多大，再按倍率撑开画布；超过预览区的部分靠滚动平移。
  const viewportRef = useRef<HTMLDivElement | null>(null);
  const [viewport, setViewport] = useState({ width: 0, height: 0 });
  const factor = zoom ?? 1;
  const wheelAnchorRef = useRef<ZoomAnchor | null>(null);
  useEffect(() => {
    const node = viewportRef.current;
    if (!node) return;
    const measure = () => setViewport({ width: node.clientWidth, height: node.clientHeight });
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(node);
    return () => observer.disconnect();
  }, []);
  // Ctrl / ⌘ + 滚轮缩放：React 的 wheel 监听是 passive 的，拦不住浏览器自己的页面缩放，这里用原生监听。
  useEffect(() => {
    const node = viewportRef.current;
    if (!node) return;
    const onWheel = (event: WheelEvent) => {
      if (!event.ctrlKey && !event.metaKey) return;
      event.preventDefault();
      const rect = node.getBoundingClientRect();
      const offset = { x: event.clientX - rect.left - VIEWPORT_PADDING, y: event.clientY - rect.top - VIEWPORT_PADDING };
      const scroll = { left: node.scrollLeft, top: node.scrollTop };
      // 函数式更新：连续的捏合手势每一下都接着上一下的结果；锚点记下缩放前的倍率。
      onZoom((current) => {
        const previous = current ?? 1;
        wheelAnchorRef.current = { offset, scroll, previous };
        return wheelZoom(previous, event.deltaY);
      });
    };
    node.addEventListener("wheel", onWheel, { passive: false });
    return () => node.removeEventListener("wheel", onWheel);
  }, [onZoom]);
  // 滚轮缩放后，让光标下的那个画布点留在原处（在浏览器绘制之前校正滚动位置，不闪）。
  useLayoutEffect(() => {
    const anchor = wheelAnchorRef.current;
    const node = viewportRef.current;
    if (!anchor || !node) return;
    wheelAnchorRef.current = null;
    const next = anchoredScroll(anchor.scroll, anchor.offset, anchor.previous, factor);
    node.scrollLeft = next.left;
    node.scrollTop = next.top;
  }, [factor]);
  const scale = fitScale(viewport, scene.canvas);
  const canvasWidth = shot ? Math.round(scene.canvas.width * scale * factor) : 0;
  const canvasHeight = shot ? Math.round(scene.canvas.height * scale * factor) : 0;
  const shotId = shot?.id;
  const hasAudio = shot?.has_audio ?? false;
  // 选中分镜时显示末帧（完整画面），按播放时从头开始。
  const [time, setTime] = useState(duration);
  const [playing, setPlaying] = useState(false);
  const timeRef = useRef(duration);
  const lastRef = useRef<number | null>(null);
  const audioRef = useRef<HTMLAudioElement>(null);
  const bgmRef = useRef<HTMLAudioElement>(null);
  // BGM 设置的引用（effect 里逐帧读，不进依赖数组）；源时长加载后记下，供循环取模。
  const musicRef = useRef<MusicData | null>(null);
  const bgmDurationRef = useRef(0);
  useEffect(() => {
    musicRef.current = music ?? null;
  }, [music]);

  // LaTeX 公式的 KaTeX 字体：首次出现公式前先加载，与 Remotion 成片等待同一组字体。
  const latex = shot?.scene ? sceneUsesLatex(shot.scene) : false;
  useEffect(() => {
    if (latex) loadLatexFonts().catch(() => undefined);
  }, [latex]);

  // 媒体库引用（media://key）在后端有流式播放端点；与成片渲染用的是同一份对象。
  const resolveMediaSrc = useCallback(
    (src: string) => (isMediaRef(src) ? `${API_BASE}/api/media/${mediaKeyOf(src)}` : src),
    [],
  );

  useEffect(() => {
    if (!playing) {
      lastRef.current = null;
      return;
    }
    let raf = 0;
    const tick = (now: number) => {
      if (lastRef.current !== null) {
        timeRef.current += (now - lastRef.current) / 1000;
      }
      lastRef.current = now;
      if (timeRef.current >= duration) {
        timeRef.current = 0;
        // 画面循环时配音一起回到起点；配音若已自然播完（ended），重置位置后要重新触发播放。
        const audio = audioRef.current;
        if (audio) {
          audio.currentTime = 0;
          audio.play().catch(() => {});
        }
      }
      setTime(timeRef.current);
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [playing, duration]);

  // audioUrl 带防缓存时间戳，按分镜标量依赖设置一次即可：播放中每帧重渲染，
  // src 属性若随之重算会让 audio 不断重新加载、永远播不出声。
  useEffect(() => {
    const audio = audioRef.current;
    if (!audio || !hasAudio || !shotId) return;
    audio.src = api.audioUrl(shotId);
  }, [hasAudio, shotId]);

  // 预览 = 画面 + 旁白配音，与成片一致；音频缺失或加载失败时静默降级为纯画面。
  useEffect(() => {
    const audio = audioRef.current;
    if (!audio) return;
    if (playing) {
      syncAudioTime(audio, timeRef.current);
      audio.play().catch(() => {});
    } else {
      audio.pause();
    }
  }, [playing]);

  // 背景音乐（PRD §5.7.3）：与成片同一组参数。音量逐帧按包络算；播放位置偏差超过 0.3 秒
  // 才校正（裁剪段循环的取模位置），像旁白音频一样避免频繁 seek。
  useEffect(() => {
    const bgm = bgmRef.current;
    if (!bgm || !music) return;
    bgm.src = `${API_BASE}/api/media/${music.key}`;
    bgm.loop = false;
    const onMeta = () => {
      bgmDurationRef.current = bgm.duration || 0;
    };
    bgm.addEventListener("loadedmetadata", onMeta);
    return () => {
      bgm.removeEventListener("loadedmetadata", onMeta);
      bgm.removeAttribute("src");
    };
  }, [music]);

  useEffect(() => {
    const bgm = bgmRef.current;
    if (!bgm || !music) return;
    if (playing) {
      syncBgmTime(bgm, timeRef.current, music, bgmDurationRef.current || 1);
      bgm.play().catch(() => {});
    } else {
      bgm.pause();
    }
  }, [playing, music]);

  useEffect(() => {
    if (!playing) return;
    let raf = 0;
    const tick = () => {
      const bgm = bgmRef.current;
      if (bgm && music) {
        bgm.volume = musicVolumeAt(timeRef.current, music, duration);
        const expected = bgmSourceTime(timeRef.current, music, bgmDurationRef.current || 1);
        if (Math.abs(bgm.currentTime - expected) > 0.3) bgm.currentTime = expected;
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [playing, music, duration]);

  const seek = (value: number) => {
    timeRef.current = value;
    setTime(value);
    const audio = audioRef.current;
    if (audio) syncAudioTime(audio, value);
    const bgm = bgmRef.current;
    if (bgm && musicRef.current) syncBgmTime(bgm, value, musicRef.current, bgmDurationRef.current || 1);
  };

  const togglePlay = () => {
    if (!playing && timeRef.current >= duration) {
      seek(0);
    }
    setPlaying((p) => !p);
  };

  return (
    <div className="flex h-full flex-col rounded-xl border border-line bg-sidebar p-3">
      <div ref={viewportRef} className="flex flex-1 flex-col overflow-auto rounded-lg border border-line bg-[#1a1e20] p-4">
        <div className="flex min-h-full min-w-full flex-1 items-center justify-center">
        {/* 画布尺寸由宿主给出：入场层是绝对定位的，父元素要自己撑出画布的宽高比。放大后由外层滚动平移。 */}
        <div className="relative shrink-0" style={shot ? { width: canvasWidth, height: canvasHeight } : undefined}>
          {shot ? (
            shot.scene ? (
              <>
                {/* 入场转场：预览演的是这一镜的入场（叠在黑底上），成片里由拼接时的 xfade 完成两镜之间的叠化。 */}
                <SceneEntrance transition={scene.transition} time={time} backdrop={DESIGN_TOKENS.color.black.value} radius="0.5rem">
                  <SceneRenderer
                    scene={scene}
                    time={time}
                    playing={playing}
                    height="100%"
                    className="shadow-2xl"
                    subtitles={shot.subtitles ?? undefined}
                    narrationCues={shot.narration_cues ?? undefined}
                    subtitleStyle={subtitleStyle}
                    resolveMediaSrc={resolveMediaSrc}
                    selectedElementId={selectedElementId ?? undefined}
                    onElementClick={onSelectElement}
                    onElementDragStart={editable ? (id) => {
                      // 播放中拖动会让元素自己走位，先暂停再拖。
                      setPlaying(false);
                      onDragStartElement?.(id);
                    } : undefined}
                    // 拖动与角柄只在可编辑时下发：SceneRenderer 按回调是否存在开/关拖拽与缩放手柄。
                    onElementDragEnd={editable ? onDragElement : undefined}
                    onElementResizeEnd={editable ? onResizeElement : undefined}
                  />
                </SceneEntrance>
                {guides ? <SafeAreaGuides width={scene.canvas.width} height={scene.canvas.height} /> : null}
              </>
            ) : (
              // 场景待生成：不再对着一块纯黑画布猜是不是坏了。
              <div
                className="absolute inset-0 flex flex-col items-center justify-center gap-2 rounded-2xl text-center text-sm leading-relaxed text-muted"
                style={{ background: DESIGN_TOKENS.color.black.value }}
              >
                <span>这一镜的场景还没有生成</span>
                <span className="text-xs text-muted/70">点顶部的「生成分镜」生成画面（已有场景的分镜不会重做）</span>
              </div>
            )
          ) : (
            <div className="flex h-full w-[280px] items-center justify-center text-sm text-muted">选择或新增一个分镜</div>
          )}
        </div>
        </div>
      </div>
      <div className="mt-3 flex items-center gap-2">
        <button
          type="button"
          onClick={togglePlay}
          className={cn(iconButton, "border border-line bg-panel hover:bg-hover", !shot && "opacity-40")}
          disabled={!shot}
          aria-label={playing ? "暂停" : "播放"}
        >
          <Icon name={playing ? "pause" : "play"} />
        </button>
        <span className="ml-auto w-32 whitespace-nowrap text-right font-mono text-sm text-muted">
          {time.toFixed(2)}s / {duration.toFixed(2)}s
        </span>
        {/* 画布缩放：100% 是适应窗口；点百分比回到适应窗口，Ctrl / ⌘ + 滚轮也可以缩放。 */}
        <div className="flex items-center rounded-lg border border-line bg-panel" title="画布缩放（Ctrl / ⌘ + 滚轮）">
          <button
            type="button"
            onClick={() => onZoom(stepZoom(factor, -1))}
            className={cn(iconButton, "rounded-none rounded-l-lg border-0 bg-transparent hover:bg-hover")}
            disabled={!shot || factor <= MIN_ZOOM}
            aria-label="缩小画布"
          >
            <Icon name="minus" />
          </button>
          <button
            type="button"
            onClick={() => onZoom(null)}
            className="min-w-14 px-1 py-1 text-center font-mono text-xs text-muted hover:text-ink"
            disabled={!shot}
            aria-label="画布适应窗口"
            title="点击回到适应窗口"
          >
            {Math.round(factor * 100)}%
          </button>
          <button
            type="button"
            onClick={() => onZoom(stepZoom(factor, 1))}
            className={cn(iconButton, "rounded-none rounded-r-lg border-0 bg-transparent hover:bg-hover")}
            disabled={!shot || factor >= MAX_ZOOM}
            aria-label="放大画布"
          >
            <Icon name="plus" />
          </button>
        </div>
        <button
          type="button"
          onClick={onToggleTracks}
          className={cn(iconButton, "border border-line bg-panel hover:bg-hover")}
          disabled={!shot?.scene}
          aria-pressed={tracksOpen}
          aria-label={tracksOpen ? "收起时间轴轨道" : "展开时间轴轨道"}
          title={tracksOpen ? "收起时间轴轨道，给画布让出空间" : "展开时间轴轨道"}
        >
          <Icon name={tracksOpen ? "panel-close" : "panel-open"} />
        </button>
        <button
          type="button"
          onClick={onToggleGuides}
          className={cn(iconButton, "border border-line bg-panel hover:bg-hover", guides && "border-accent/50 text-accent-ink")}
          aria-pressed={guides}
          aria-label="安全区参考线"
          title="安全区参考线"
        >
          <Icon name="frame" />
        </button>
      </div>
      {/* 多轨时间轴：刻度、场景 / 动画 / 旁白 / 字幕 / 音乐轨道与播放头，拖动即定位。 */}
      {shot?.scene ? (
        <Timeline
          shot={shot}
          time={time}
          selectedElementId={selectedElementId}
          onSeek={seek}
          onSelectElement={(id) => onSelectElement(id)}
          tracksOpen={tracksOpen}
          music={music}
          projectDuration={projectDuration}
          onOpenMusic={onOpenMusic}
          musicLocked={musicLocked}
        />
      ) : null}
      {/* 配音随主时间轴播放（见上方联动逻辑），原生 audio 控件不再单独露出。 */}
      {shot?.has_audio ? <audio ref={audioRef} preload="auto" className="hidden" aria-label="分镜旁白" /> : null}
      {music ? <audio ref={bgmRef} preload="auto" className="hidden" aria-label="背景音乐" /> : null}
    </div>
  );
}
