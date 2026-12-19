import { useEffect, useMemo, useState, type FC } from "react";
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
  type VideoRenderer,
  type WordCue,
} from "@videomaker/animation";
import { parseScene, type Scene } from "@videomaker/scene-dsl";

export const FPS = 30;

export type SceneCompositionProps = {
  scene: Scene;
  /** 相对 apps/render/public 的音频路径，例如 `audio/shot_123.mp4`。 */
  audioSrc?: string;
  subtitles?: SubtitleCue[];
  /** edge-tts 词级时间戳，供后续动画锚点使用。 */
  narrationCues?: WordCue[];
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

/**
 * 场景里有 LaTeX 公式时，等 KaTeX 字体加载完成再挂载渲染器。
 * 公式按真实排版宽度自动缩放，而排版宽度取决于字体：字体没就绪就排版，
 * 成片会截到回退字体或错误的缩放比例，与画布预览不一致。
 */
function useLatexFontsReady(scene: Scene): boolean {
  const [state] = useState(() => {
    if (!sceneUsesLatex(scene)) return { ready: true, handle: null };
    return { ready: false, handle: delayRender("加载 KaTeX 公式字体") };
  });
  const { ready, handle } = state;
  const [mounted, setMounted] = useState(ready);
  useEffect(() => {
    if (ready || handle === null) return;
    loadLatexFonts()
      .catch(() => undefined)
      .finally(() => {
        // 先同步挂载渲染器，再放行截图，保证被截到的第一帧就是字体就绪后的画面。
        flushSync(() => setMounted(true));
        continueRender(handle);
      });
  }, [ready, handle]);
  return mounted;
}

/**
 * 单个分镜的 Remotion 合成。
 * 与 web 画布预览使用同一个 SceneRenderer 与字幕层，仅时间来源不同：这里由 Remotion 帧号换算。
 */
export const SceneComposition: FC<SceneCompositionProps> = ({ scene: rawScene, audioSrc, subtitles, narrationCues }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  // 先规范化场景：补齐 Schema 默认值（fit、startAt 等）。Root 的 calculateMetadata 已经校验过，
  // 这里只为拿到带默认值的形态；万一不合法就原样交给渲染器报出具体错误。
  const scene = useMemo<Scene>(() => {
    const parsed = parseScene(rawScene);
    return parsed.success ? parsed.data : rawScene;
  }, [rawScene]);
  const ready = useLatexFontsReady(scene);

  return (
    <AbsoluteFill>
      {ready ? (
        <SceneRenderer
          scene={scene}
          time={frame / fps}
          width="100%"
          height="100%"
          subtitles={subtitles}
          narrationCues={narrationCues}
          videoRenderer={videoRenderer}
          resolveMediaSrc={resolveMediaSrc}
        />
      ) : null}
      {audioSrc ? <Audio src={staticFile(audioSrc)} /> : null}
    </AbsoluteFill>
  );
};
