import { useEffect, useMemo, useRef, useState, type FC, type RefObject } from "react";
import { flushSync } from "react-dom";
import { AbsoluteFill, Audio, OffthreadVideo, continueRender, delayRender, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import {
  SceneRenderer,
  isMediaRef,
  loadLatexFonts,
  mediaFileName,
  mediaKeyOf,
  sceneUsesLatex,
  type SubtitleCue,
  type SubtitleStyle,
  type VideoRenderer,
  type WordCue,
} from "@videomaker/animation";
import { parseScene, type Scene } from "@videomaker/scene-dsl";

export const FPS = 30;

/** 等图片的兜底时长（毫秒）：个别图片取不到也照常出片（渲染成空图），不让整个导出卡在这里。 */
const IMAGE_TIMEOUT_MS = 10_000;

export type SceneCompositionProps = {
  scene: Scene;
  /** 相对 apps/render/public 的音频路径，例如 `audio/shot_123.mp4`。 */
  audioSrc?: string;
  subtitles?: SubtitleCue[];
  /** edge-tts 词级时间戳，供后续动画锚点使用。 */
  narrationCues?: WordCue[];
  /** 项目级字幕样式（PRD §5.7.2）；缺省与原有渲染一致。 */
  subtitleStyle?: SubtitleStyle;
};

/**
 * 成片里的视频：OffthreadVideo 按 Remotion 帧号提取视频帧，结果逐帧确定；
 * 直接用 <video> 标签在无头渲染下会截到不确定的帧。
 * 导出任务已把 `media://key` 引用的媒体放进 public/media，这里落成 staticFile 路径。
 */
const videoRenderer: VideoRenderer = ({ src, fit, startAt }) => (
  <OffthreadVideo
    src={src}
    muted
    startFrom={Math.round(startAt * FPS)}
    style={{ width: "100%", height: "100%", objectFit: fit }}
  />
);

const resolveMediaSrc = (src: string): string =>
  isMediaRef(src) ? staticFile(`media/${mediaFileName(mediaKeyOf(src))}`) : src;

/** 场景里 image 元素解析后的地址（去重）。 */
function imageSources(scene: Scene): string[] {
  const sources = new Set<string>();
  for (const element of scene.elements) {
    if (element.type === "image") sources.add(resolveMediaSrc(element.props.src));
  }
  return [...sources];
}

/** 先把图片加载并解码进内存缓存。加载失败或超时也放行：渲染器会画出空图框，与画布预览里看到的一致。 */
function preloadImage(src: string): Promise<void> {
  return new Promise((resolve) => {
    const image = new Image();
    const done = () => {
      clearTimeout(timer);
      resolve();
    };
    const timer = setTimeout(done, IMAGE_TIMEOUT_MS);
    image.onload = () => image.decode().catch(() => undefined).then(done);
    image.onerror = done;
    image.src = src;
  });
}

/**
 * 场景资源就绪前不放行截图，渲染器也在就绪后才挂载。
 *
 * - LaTeX 公式：等 KaTeX 字体加载完成。公式按真实排版宽度自动缩放，而排版宽度取决于字体：字体没就绪就排版，
 *   成片会截到回退字体或错误的缩放比例，与画布预览不一致。
 * - 图片素材：Remotion 只等 `<Img>` / OffthreadVideo 这类自带处理的组件，SVG `<image>` 不在其中——素材库的图片
 *   就是走这条路，不等的话截到空白只是时间问题。先在挂载前加载并解码，挂载后再等渲染器里的 `<image>` 逐个报 load
 *   （此时直接命中内存缓存），最后才放行。
 */
function useSceneAssetsReady(scene: Scene, root: RefObject<HTMLDivElement | null>): boolean {
  const [state] = useState(() => {
    const latex = sceneUsesLatex(scene);
    const images = imageSources(scene);
    if (!latex && images.length === 0) return { handle: null, latex, images };
    return { handle: delayRender("加载场景资源（公式字体 / 图片素材）"), latex, images };
  });
  const [mounted, setMounted] = useState(state.handle === null);
  useEffect(() => {
    const { handle, latex, images } = state;
    if (handle === null) return;
    let timer: ReturnType<typeof setTimeout> | undefined;
    // 句柄只放行一次。组件若在等待期间被卸载（合成换 props 重新挂载），旧句柄也照常放行，否则整页卡在等待里。
    let released = false;
    const release = () => {
      if (released) return;
      released = true;
      clearTimeout(timer);
      continueRender(handle);
    };
    const waits: Promise<unknown>[] = [];
    if (latex) waits.push(loadLatexFonts().catch(() => undefined));
    if (images.length > 0) waits.push(Promise.all(images.map(preloadImage)));
    Promise.all(waits).then(() => {
      // 先同步挂载渲染器，保证被截到的第一帧就是资源就绪后的画面。
      flushSync(() => setMounted(true));
      const elements = root.current ? [...root.current.querySelectorAll("image")] : [];
      if (elements.length === 0) {
        release();
        return;
      }
      // 公式字体此时已就绪：图片这边最多再等到兜底时长，不会因为等图把没挂载渲染器的空画面放出去。
      timer = setTimeout(release, IMAGE_TIMEOUT_MS);
      let pending = elements.length;
      const settled = () => {
        pending -= 1;
        if (pending === 0) release();
      };
      for (const element of elements) {
        element.addEventListener("load", settled, { once: true });
        element.addEventListener("error", settled, { once: true });
      }
    });
  }, [state, root]);
  return mounted;
}

/**
 * 单个分镜的 Remotion 合成。
 * 与 web 画布预览使用同一个 SceneRenderer 与字幕层，仅时间来源不同：这里由 Remotion 帧号换算。
 */
export const SceneComposition: FC<SceneCompositionProps> = ({
  scene: rawScene,
  audioSrc,
  subtitles,
  narrationCues,
  subtitleStyle,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  // 先规范化场景：补齐 Schema 默认值（fit、startAt 等）。Root 的 calculateMetadata 已经校验过，
  // 这里只为拿到带默认值的形态；万一不合法就原样交给渲染器报出具体错误。
  const scene = useMemo<Scene>(() => {
    const parsed = parseScene(rawScene);
    return parsed.success ? parsed.data : rawScene;
  }, [rawScene]);
  const root = useRef<HTMLDivElement>(null);
  const ready = useSceneAssetsReady(scene, root);

  return (
    <AbsoluteFill ref={root}>
      {ready ? (
        <SceneRenderer
          scene={scene}
          time={frame / fps}
          width="100%"
          height="100%"
          subtitles={subtitles}
          narrationCues={narrationCues}
          subtitleStyle={subtitleStyle}
          videoRenderer={videoRenderer}
          resolveMediaSrc={resolveMediaSrc}
        />
      ) : null}
      {audioSrc ? <Audio src={staticFile(audioSrc)} /> : null}
    </AbsoluteFill>
  );
};
