"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { SceneEntrance, SceneRenderer, isMediaRef, loadLatexFonts, mediaKeyOf, sampleScene, sceneUsesLatex, type Point } from "@videomaker/animation";
import { DESIGN_TOKENS } from "@videomaker/scene-dsl";
import { API_BASE, api } from "@/lib/api";
import { useSettings } from "@/lib/settings";
import type { Shot } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Icon } from "@/components/icon";
import { iconButton } from "@/components/ui";

interface ScenePlayerProps {
  shot: Shot | null;
  selectedElementId: string | null;
  onSelectElement: (id: string) => void;
  /** 拖动开始（位移已超过阈值）：用于让宿主选中被拖元素。 */
  onDragStartElement?: (id: string) => void;
  /** 拖动结束：提交累计位移（画布坐标）。 */
  onDragElement: (id: string, delta: Point) => void;
}

interface PlayerProps extends ScenePlayerProps {
  guides: boolean;
  onToggleGuides: () => void;
}

const FALLBACK_SCENE = sampleScene;

/** 画布预览与本地时间轴。与 Remotion 成片共用 SceneRenderer 与字幕层。 */
export function ScenePlayer(props: ScenePlayerProps) {
  const { settings } = useSettings();
  // null = 跟随工作区设置；用户在播放器里切换后以本次选择为准。放在外层，切分镜不重置。
  const [guidesOverride, setGuidesOverride] = useState<boolean | null>(null);
  const guides = guidesOverride ?? settings.safeArea;
  // 以分镜 id 作为 key 重挂载，切换分镜时时间轴自然归零。
  return <PlayerInner key={props.shot?.id ?? "none"} {...props} guides={guides} onToggleGuides={() => setGuidesOverride(!guides)} />;
}

/** 竖屏平台 UI 遮挡区与安全边距参考线：仅预览用，不进成片。顶部 12% 为状态栏 / 标题区，底部与字幕层下沿对齐。 */
function SafeAreaGuides({ width, height }: { width: number; height: number }) {
  const inset = width * 0.05;
  const top = height * 0.12;
  const bottom = height * 0.855;
  const mid = width / 2;
  return (
    <svg viewBox={`0 0 ${width} ${height}`} className="pointer-events-none absolute inset-0 h-full w-full" aria-hidden="true">
      <g fill="#ffffff" fillOpacity={0.08}>
        <rect x={0} y={0} width={width} height={top} />
        <rect x={0} y={bottom} width={width} height={height - bottom} />
      </g>
      <g fill="none" stroke="#ffffff" strokeOpacity={0.7} strokeWidth={1.5}>
        <rect x={inset} y={inset} width={width - inset * 2} height={height - inset * 2} strokeDasharray="24 16" vectorEffect="non-scaling-stroke" />
        <path d={`M0 ${top}h${width}M0 ${bottom}h${width}`} vectorEffect="non-scaling-stroke" />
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

function PlayerInner({ shot, selectedElementId, onSelectElement, onDragStartElement, onDragElement, guides, onToggleGuides }: PlayerProps) {
  const scene = shot?.scene ?? FALLBACK_SCENE;
  const duration = shot?.scene ? shot.scene.duration : 0;
  const shotId = shot?.id;
  const hasAudio = shot?.has_audio ?? false;
  // 选中分镜时显示末帧（完整画面），按播放时从头开始。
  const [time, setTime] = useState(duration);
  const [playing, setPlaying] = useState(false);
  const timeRef = useRef(duration);
  const lastRef = useRef<number | null>(null);
  const audioRef = useRef<HTMLAudioElement>(null);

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

  const seek = (value: number) => {
    timeRef.current = value;
    setTime(value);
    const audio = audioRef.current;
    if (audio) syncAudioTime(audio, value);
  };

  const togglePlay = () => {
    if (!playing && timeRef.current >= duration) {
      seek(0);
    }
    setPlaying((p) => !p);
  };

  return (
    <div className="flex h-full flex-col rounded-xl border border-line bg-sidebar p-3">
      <div className="flex flex-1 items-center justify-center overflow-hidden rounded-lg border border-line bg-[#1a1e20] p-4">
        {/* 画布尺寸由宿主给出：入场层是绝对定位的，父元素要自己撑出画布的宽高比。 */}
        <div className="relative h-full max-h-full" style={shot ? { aspectRatio: `${scene.canvas.width} / ${scene.canvas.height}`, maxWidth: "100%" } : undefined}>
          {shot ? (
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
                  resolveMediaSrc={resolveMediaSrc}
                  selectedElementId={selectedElementId ?? undefined}
                  onElementClick={onSelectElement}
                  onElementDragStart={(id) => {
                    // 播放中拖动会让元素自己走位，先暂停再拖。
                    setPlaying(false);
                    onDragStartElement?.(id);
                  }}
                  onElementDragEnd={onDragElement}
                />
              </SceneEntrance>
              {guides ? <SafeAreaGuides width={scene.canvas.width} height={scene.canvas.height} /> : null}
            </>
          ) : (
            <div className="flex h-full w-[280px] items-center justify-center text-sm text-muted">选择或新增一个分镜</div>
          )}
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
        <input
          type="range"
          min={0}
          max={Math.max(duration, 0.01)}
          step={0.01}
          value={Math.min(time, duration)}
          onChange={(e) => seek(Number(e.target.value))}
          disabled={!shot}
          className="min-h-11 min-w-0 flex-1 accent-accent"
          aria-label="时间轴"
        />
        <span className="w-32 whitespace-nowrap text-right font-mono text-sm text-muted">
          {time.toFixed(2)}s / {duration.toFixed(2)}s
        </span>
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
      {/* 配音随主时间轴播放（见上方联动逻辑），原生 audio 控件不再单独露出。 */}
      {shot?.has_audio ? <audio ref={audioRef} preload="auto" className="hidden" aria-label="分镜旁白" /> : null}
    </div>
  );
}
