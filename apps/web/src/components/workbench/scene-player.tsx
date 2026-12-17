"use client";

import { useEffect, useRef, useState } from "react";
import { SceneRenderer, sampleScene, type Point } from "@videomaker/animation";
import { api } from "@/lib/api";
import type { Shot } from "@/lib/types";
import { cn } from "@/lib/utils";

interface ScenePlayerProps {
  shot: Shot | null;
  selectedElementId: string | null;
  onSelectElement: (id: string) => void;
  /** 拖动开始（位移已超过阈值）：用于让宿主选中被拖元素。 */
  onDragStartElement?: (id: string) => void;
  /** 拖动结束：提交累计位移（画布坐标）。 */
  onDragElement: (id: string, delta: Point) => void;
}

const FALLBACK_SCENE = sampleScene;

/** 画布预览与本地时间轴。与 Remotion 成片共用 SceneRenderer 与字幕层。 */
export function ScenePlayer(props: ScenePlayerProps) {
  // 以分镜 id 作为 key 重挂载，切换分镜时时间轴自然归零。
  return <PlayerInner key={props.shot?.id ?? "none"} {...props} />;
}

function PlayerInner({ shot, selectedElementId, onSelectElement, onDragStartElement, onDragElement }: ScenePlayerProps) {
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
    <div className="flex h-full flex-col">
      <div className="flex flex-1 items-center justify-center overflow-hidden rounded-xl border border-slate-800 bg-slate-950 p-4">
        <div className="h-full max-h-full">
          {shot ? (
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
          ) : (
            <div className="flex h-full w-[280px] items-center justify-center text-sm text-slate-500">选择或新增一个分镜</div>
          )}
        </div>
      </div>
      <div className="mt-3 flex items-center gap-3">
        <button
          type="button"
          onClick={togglePlay}
          className={cn("flex h-9 w-9 items-center justify-center rounded-full bg-slate-800 text-sm hover:bg-slate-700", !shot && "opacity-40")}
          disabled={!shot}
          aria-label={playing ? "暂停" : "播放"}
        >
          {playing ? "❚❚" : "▶"}
        </button>
        <input
          type="range"
          min={0}
          max={Math.max(duration, 0.01)}
          step={0.01}
          value={Math.min(time, duration)}
          onChange={(e) => seek(Number(e.target.value))}
          disabled={!shot}
          className="flex-1"
          aria-label="时间轴"
        />
        <span className="w-24 text-right font-mono text-xs text-slate-400">
          {time.toFixed(2)}s / {duration.toFixed(2)}s
        </span>
      </div>
      {shot?.has_audio ? (
        <div className="mt-2 flex items-center gap-2 text-xs text-slate-500">
          <span>旁白</span>
          <audio controls src={api.audioUrl(shot.id)} className="h-8 flex-1" preload="none" />
        </div>
      ) : null}
    </div>
  );
}
