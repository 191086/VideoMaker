"use client";

import { useEffect, useRef, useState } from "react";
import { SceneRenderer, sampleScene, type Point } from "@videomaker/animation";
import { api } from "@/lib/api";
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

function PlayerInner({ shot, selectedElementId, onSelectElement, onDragStartElement, onDragElement, guides, onToggleGuides }: PlayerProps) {
  const scene = shot?.scene ?? FALLBACK_SCENE;
  const duration = shot?.scene ? shot.scene.duration : 0;
  // 选中分镜时显示末帧（完整画面），按播放时从头开始。
  const [time, setTime] = useState(duration);
  const [playing, setPlaying] = useState(false);
  const timeRef = useRef(duration);
  const lastRef = useRef<number | null>(null);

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
      }
      setTime(timeRef.current);
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [playing, duration]);

  const seek = (value: number) => {
    timeRef.current = value;
    setTime(value);
  };

  const togglePlay = () => {
    if (!playing && timeRef.current >= duration) {
      timeRef.current = 0;
      setTime(0);
    }
    setPlaying((p) => !p);
  };

  return (
    <div className="flex h-full flex-col rounded-xl border border-line bg-sidebar p-3">
      <div className="flex flex-1 items-center justify-center overflow-hidden rounded-lg border border-line bg-[#1a1e20] p-4">
        <div className="relative h-full max-h-full">
          {shot ? (
            <>
              <SceneRenderer
                scene={scene}
                time={time}
                height="100%"
                className="max-w-full rounded-lg shadow-2xl"
                subtitles={shot.subtitles ?? undefined}
                selectedElementId={selectedElementId ?? undefined}
                onElementClick={onSelectElement}
                onElementDragStart={(id) => {
                  // 播放中拖动会让元素自己走位，先暂停再拖。
                  setPlaying(false);
                  onDragStartElement?.(id);
                }}
                onElementDragEnd={onDragElement}
              />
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
      {shot?.has_audio ? (
        <div className="mt-2 flex items-center text-xs text-muted">
          <audio controls src={api.audioUrl(shot.id)} aria-label="分镜旁白" className="h-8 flex-1" preload="none" />
        </div>
      ) : null}
    </div>
  );
}
