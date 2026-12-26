"use client";

import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { transitionSeconds, type SubtitleCue, type WordCue } from "@videomaker/animation";
import type { Scene, SceneAnimation, TransitionType } from "@videomaker/scene-dsl";
import type { MusicData, Shot } from "@/lib/types";
import { cn } from "@/lib/utils";
import { formatTick, groupCues, packRows, positionToTime, tickStep, tickTimes, timeToPercent } from "@/lib/timeline";

/** 左侧轨道名的宽度（像素）：刻度、竖线与播放头都从它右边开始算。 */
const GUTTER = 52;
/** 一行轨道的高度（像素）。 */
const ROW = 22;

const ANIMATION_LABELS: Partial<Record<SceneAnimation["type"], string>> = {
  move: "位移",
  scale: "缩放",
  fade_in: "淡入",
  fade_out: "淡出",
  highlight: "高亮",
  draw: "绘制",
  text_change: "文字变化",
};

const TRANSITION_LABELS: Record<Exclude<TransitionType, "none">, string> = {
  fade: "淡入",
  slide: "滑入",
  wipe: "擦除",
};

interface TimelineProps {
  shot: Shot;
  time: number;
  selectedElementId: string | null;
  onSeek: (time: number) => void;
  /** 点动画条：选中它作用的元素。 */
  onSelectElement: (id: string) => void;
  /** false：只留刻度与播放头（给画布让出空间）。 */
  tracksOpen: boolean;
  /** 项目级背景音乐（PRD §5.7.3）；有则点亮音乐轨，点击打开音乐设置。 */
  music?: MusicData | null;
  /** 音乐轨总长（全部分镜的时长）；没有时退回本镜时长。 */
  projectDuration?: number;
  onOpenMusic?: () => void;
  /** AI 任务进行中（设计 §7，owner 决策⑤）：音乐轨入口停用。 */
  musicLocked?: boolean;
}

interface BarProps {
  start: number;
  end: number;
  duration: number;
  label: string;
  title: string;
  className?: string;
  onClick?: () => void;
}

/** 轨道上的条：按起止时间定位。 */
function Bar({ start, end, duration, label, title, className, onClick }: BarProps) {
  const left = timeToPercent(start, duration);
  const width = Math.max(0, timeToPercent(end, duration) - left);
  return (
    <div
      className={cn("absolute inset-y-0 z-20 flex items-center overflow-hidden whitespace-nowrap rounded-sm border px-1.5 text-[11px]", onClick && "cursor-pointer hover:brightness-110", className)}
      style={{ left: `${left}%`, width: `${width}%` }}
      title={title}
      // 按下动画条不擦洗时间轴；点击（没有拖动）才选中元素。
      onPointerDown={(event) => event.stopPropagation()}
      onClick={onClick}
    >
      <span className="truncate">{label}</span>
    </div>
  );
}

/** 轨道：左侧名字 + 右侧按时间定位的内容。 */
function Track({ name, style, children }: { name: string; style?: CSSProperties; children: ReactNode }) {
  return (
    <div className="flex items-stretch" style={style}>
      <div className="flex shrink-0 items-center text-[11px] text-muted" style={{ width: GUTTER }}>
        {name}
      </div>
      <div className="relative flex-1 overflow-hidden rounded border border-line/70 bg-panel/60">{children}</div>
    </div>
  );
}

function Empty({ children }: { children: ReactNode }) {
  return <span className="absolute inset-y-0 left-2 flex items-center text-[11px] text-muted">{children}</span>;
}

/**
 * 多轨时间轴（PRD §5.6.1）：刻度、场景 / 动画 / 旁白 / 字幕 / 音乐五条轨道与播放头。
 * 在时间轴上按下并拖动就是擦洗：按下的位置就是播放头要去的时间（不依赖各浏览器对原生滑块的点击行为）；
 * 动画条叠在上面，按下它不擦洗、点击选中元素。另有一个只给键盘与读屏用的透明滑块（方向键微调）。
 * 只读展示，不在这里编辑动画的起止时间。
 */
export function Timeline({ shot, time, selectedElementId, onSeek, onSelectElement, tracksOpen, music, projectDuration, onOpenMusic, musicLocked = false }: TimelineProps) {
  const scene = shot.scene as Scene | null;
  const duration = scene?.duration ?? 0;
  const lanesRef = useRef<HTMLDivElement | null>(null);
  const [lanesWidth, setLanesWidth] = useState(0);
  useEffect(() => {
    const node = lanesRef.current;
    if (!node) return;
    const measure = () => setLanesWidth(node.clientWidth);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(node);
    return () => observer.disconnect();
  }, []);

  const step = tickStep(duration, lanesWidth);
  const ticks = tickTimes(duration, step);
  const animations = scene?.animations ?? [];
  const rows = packRows(animations);
  const typeOf = (id: string) => scene?.elements.find((element) => element.id === id)?.type;
  const cues = shot.narration_cues as WordCue[] | null | undefined;
  const narrationGroups = cues?.length ? groupCues(cues) : null;
  const subtitles = (shot.subtitles ?? []) as SubtitleCue[];
  const transition = scene?.transition ?? null;
  const transitionSpan = transitionSeconds(transition);
  // 擦洗：记下指针是否按下，移动过程中持续定位。
  const scrubbingRef = useRef(false);
  const seekAt = (clientX: number) => {
    const lanes = lanesRef.current;
    if (!lanes) return;
    const rect = lanes.getBoundingClientRect();
    onSeek(positionToTime((clientX - rect.left) / rect.width, duration));
  };

  if (!(duration > 0)) return null;
  const at = (ratio: number) => `calc(${GUTTER}px + (100% - ${GUTTER}px) * ${ratio})`;

  return (
    <div
      className="relative touch-none select-none rounded-lg border border-line bg-sidebar p-2 focus-within:ring-1 focus-within:ring-accent/50"
      aria-label="多轨时间轴"
      onPointerDown={(event) => {
        if (event.button !== 0) return;
        scrubbingRef.current = true;
        // 先定位再捕获指针：捕获失败（例如脚本派生的事件）也不影响这一次点击。
        seekAt(event.clientX);
        event.currentTarget.setPointerCapture(event.pointerId);
      }}
      onPointerMove={(event) => {
        if (scrubbingRef.current) seekAt(event.clientX);
      }}
      onPointerUp={(event) => {
        if (!scrubbingRef.current) return;
        scrubbingRef.current = false;
        if (event.currentTarget.hasPointerCapture(event.pointerId)) event.currentTarget.releasePointerCapture(event.pointerId);
      }}
      onPointerCancel={() => {
        scrubbingRef.current = false;
      }}
    >
      {/* 时间刻度 */}
      <div className="flex">
        <div style={{ width: GUTTER }} />
        <div ref={lanesRef} className="relative h-5 flex-1">
          {ticks.map((tick, index) => (
            <span
              key={tick}
              className={cn(
                "absolute top-0 font-mono text-[10px] leading-5 text-muted",
                index === 0 ? "" : index === ticks.length - 1 ? "-translate-x-full" : "-translate-x-1/2",
              )}
              style={{ left: `${timeToPercent(tick, duration)}%` }}
            >
              {formatTick(tick)}
            </span>
          ))}
        </div>
      </div>
      {tracksOpen ? (
        <div className="relative mt-1 space-y-1">
          {ticks.map((tick) => (
            <span key={tick} className="pointer-events-none absolute inset-y-0 z-10 w-px bg-line/60" style={{ left: at(tick / duration) }} />
          ))}
          <Track name="场景" style={{ height: ROW }}>
            <Bar start={0} end={duration} duration={duration} label={shot.title} title={`场景：${shot.title}`} className="z-0 border-accent/40 bg-selected text-ink" />
            {transition && transition.type !== "none" ? (
              <div
                className="absolute inset-y-0 z-20 border border-warning/70 bg-warning/30"
                style={{ left: 0, width: `${timeToPercent(transitionSpan, duration)}%` }}
                title={`入场转场：${TRANSITION_LABELS[transition.type]}（${transitionSpan} 秒）`}
              />
            ) : null}
          </Track>
          <Track name="动画" style={{ height: Math.max(1, rows.length) * ROW }}>
            {rows.length === 0 ? <Empty>没有动画</Empty> : null}
            {rows.map((row, index) => (
              <div key={index} className="absolute inset-x-0" style={{ top: index * ROW, height: ROW }}>
                {row.map((animation, position) => {
                  const selected = animation.target === selectedElementId;
                  return (
                    <Bar
                      key={`${animation.target}-${animation.start}-${position}`}
                      start={animation.start}
                      end={animation.end}
                      duration={duration}
                      // 类型放前面：块窄被截断时先看到动画类型，而不是元素名开头的单字母。
                      label={`${ANIMATION_LABELS[animation.type] ?? animation.type} · ${animation.target}`}
                      title={`${animation.target}${typeOf(animation.target) ? `（${typeOf(animation.target)}）` : ""} · ${ANIMATION_LABELS[animation.type] ?? animation.type}：${animation.start} ~ ${animation.end} 秒`}
                      className={selected ? "border-accent bg-accent text-background" : "border-accent/50 bg-accent/20 text-ink"}
                      onClick={() => onSelectElement(animation.target)}
                    />
                  );
                })}
              </div>
            ))}
          </Track>
          <Track name="旁白" style={{ height: ROW }}>
            {narrationGroups ? (
              narrationGroups.map((group, index) => (
                <Bar key={index} start={group.start} end={group.end} duration={duration} label={group.text} title={`旁白：${group.text}`} className="border-avatar-ink/50 bg-avatar text-avatar-ink" />
              ))
            ) : (
              <Bar start={0} end={duration} duration={duration} label={shot.narration || "（没有旁白）"} title="旁白：还没有配音，按整段显示" className="border-line bg-hover text-muted" />
            )}
          </Track>
          <Track name="字幕" style={{ height: ROW }}>
            {subtitles.length > 0 ? (
              subtitles.map((cue, index) => (
                <Bar key={`${cue.start}-${index}`} start={cue.start} end={cue.end} duration={duration} label={cue.text} title={`字幕：${cue.text}`} className="border-success/50 bg-success-panel text-success" />
              ))
            ) : (
              <Empty>没有字幕</Empty>
            )}
          </Track>
          <Track name="音乐" style={{ height: ROW }}>
            {music && onOpenMusic ? (
              <button
                type="button"
                className="h-full w-full disabled:cursor-not-allowed disabled:opacity-50"
                onClick={onOpenMusic}
                disabled={musicLocked}
                // 容器的 onPointerDown 会擦洗并捕获指针：不拦住的话 click 会派发给容器，弹窗打不开（与动画条同理）。
                onPointerDown={(event) => event.stopPropagation()}
                title={musicLocked ? "任务生成中，背景音乐暂不可编辑" : "点击编辑背景音乐"}
              >
                <Bar start={0} end={projectDuration || duration} duration={projectDuration || duration} label={`背景音乐（音量 ${(music.volume * 100).toFixed(0)}%）`} title="背景音乐：点击编辑" className="border-accent/50 bg-selected text-accent-ink" />
              </button>
            ) : (
              <button
                type="button"
                className="h-full w-full disabled:cursor-not-allowed disabled:opacity-50"
                onClick={onOpenMusic}
                disabled={musicLocked}
                onPointerDown={(event) => event.stopPropagation()}
                title={musicLocked ? "任务生成中，背景音乐暂不可设置" : "点击设置背景音乐"}
              >
                <Empty>{onOpenMusic ? "暂无背景音乐，点击设置" : "暂无背景音乐"}</Empty>
              </button>
            )}
          </Track>
        </div>
      ) : null}
      {/* 播放头：贯穿刻度与所有轨道 */}
      <div className="pointer-events-none absolute inset-y-0 z-30 w-px bg-accent" style={{ left: at(Math.min(1, Math.max(0, time / duration))) }}>
        <span className="absolute left-1/2 top-0 -translate-x-1/2 border-x-[5px] border-t-[6px] border-x-transparent border-t-accent" />
      </div>
      {/* 只给键盘与读屏用的滑块：方向键微调播放头；指针操作由外层的擦洗处理。 */}
      <input
        type="range"
        min={0}
        max={duration}
        step={0.01}
        value={Math.min(time, duration)}
        onChange={(event) => onSeek(Number(event.target.value))}
        className="pointer-events-none absolute inset-y-0 right-0 z-10 h-full opacity-0"
        style={{ left: GUTTER }}
        aria-label="时间轴"
        tabIndex={0}
      />
    </div>
  );
}
