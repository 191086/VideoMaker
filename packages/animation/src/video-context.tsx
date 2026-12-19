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

/** 场景的当前时间（秒）：HTML video 靠它决定播放 / 暂停与对齐。 */
export const VideoTimeContext = createContext(0);

/**
 * 画布预览用的 HTML video：跟随场景时间轴播放。
 * 场景时间在走时让视频自己播（只在偏差过大时校正），场景时间停住（暂停、拖动播放头）时
 * 把视频停在对应的那一帧。
 */
export function HtmlVideo({ src, fit, startAt }: VideoSource): ReactElement {
  const ref = useRef<HTMLVideoElement | null>(null);
  const time = useContext(VideoTimeContext);
  const timeRef = useRef(time);
  timeRef.current = time;
  const startRef = useRef(startAt);
  startRef.current = startAt;

  useEffect(() => {
    let raf = 0;
    let last = Number.NaN;
    let still = 0;
    const tick = () => {
      const video = ref.current;
      const now = timeRef.current;
      if (video && Number.isFinite(now)) {
        const target = videoTimeAt(startRef.current, now);
        // 场景时间连续约 100ms 没变即视为停住。
        still = now === last ? still + 1 : 0;
        last = now;
        if (video.readyState > 0 && Math.abs(video.currentTime - target) > (still > 6 ? 0.04 : 0.12)) {
          video.currentTime = target;
        }
        if (still > 6) {
          if (!video.paused) video.pause();
        } else if (video.paused) {
          video.play().catch(() => undefined);
        }
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [src]);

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
