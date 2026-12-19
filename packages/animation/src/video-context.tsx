import { createContext, useContext, useEffect, useRef, type ReactElement } from "react";
import { videoTimeAt } from "./video";

/**
 * 视频渲染器的注入点。
 *
 * `packages/animation` 不依赖 Remotion 或 Next：视频由宿主通过 `SceneRenderer` 的
 * `videoRenderer` 注入——画布预览用 HTML video（本文件的默认实现），Remotion 成片用
 * OffthreadVideo（apps/render）。两者消费同一个元素、同一条时间轴，位置换算共用 video.ts。
 */

export interface VideoSource {
  /** 已由宿主解析过的地址：预览是 HTTP 地址，成片是 staticFile 路径。 */
  src: string;
  fit: "contain" | "cover";
  /** 场景的 0 秒对应视频的第几秒。 */
  startAt: number;
}

export type VideoRenderer = (source: VideoSource) => ReactElement;

export interface VideoTime {
  /** 场景的当前时间（秒）。 */
  time: number;
  /** 场景时间是否在推进。 */
  playing: boolean;
}

/** 场景的时间轴状态：HTML video 靠它决定播放 / 暂停与对齐。由 SceneRenderer 的视频层 Provider 提供。 */
export const VideoTimeContext = createContext<VideoTime>({ time: 0, playing: false });

/** 播放中允许的时间偏差（秒）：视频自己走，偏差超过它才校正（切到播放、循环回起点、卡顿后追帧）。 */
const PLAY_SYNC_TOLERANCE = 0.12;

/**
 * 画布预览用的 HTML video：跟随场景时间轴。
 * 场景时间在走时让视频自己播，偏差过大才校正；场景时间停住（暂停、拖动播放头）时停在对应的那一帧。
 * 同步放在 effect 里按时间轴状态触发：只有场景时间真的变了才动视频。
 */
export function HtmlVideo({ src, fit, startAt }: VideoSource): ReactElement {
  const ref = useRef<HTMLVideoElement | null>(null);
  const { time, playing } = useContext(VideoTimeContext);
  const target = videoTimeAt(startAt, time);

  useEffect(() => {
    const video = ref.current;
    if (!video) return;
    // 停在目标帧，钳在视频时长内：场景末尾可能正好落在视频结尾，停在最后一帧之后有些浏览器会给出黑帧。
    const hold = () => {
      if (video.readyState === 0) return;
      const limit = Number.isFinite(video.duration) ? Math.max(video.duration - 0.001, 0) : target;
      video.currentTime = Math.min(target, limit);
    };
    if (!playing) {
      video.pause();
      // 元数据未就绪时设置 currentTime 无效：等 loadedmetadata 后再对齐一次。
      hold();
      video.addEventListener("loadedmetadata", hold);
      return () => video.removeEventListener("loadedmetadata", hold);
    }
    if (video.readyState > 0 && Math.abs(video.currentTime - target) > PLAY_SYNC_TOLERANCE) {
      video.currentTime = target;
    }
    if (video.paused) video.play().catch(() => undefined);
  }, [src, target, playing]);

  return (
    <video
      ref={ref}
      src={src}
      muted
      playsInline
      preload="auto"
      style={{ width: "100%", height: "100%", objectFit: fit, display: "block" }}
    />
  );
}
