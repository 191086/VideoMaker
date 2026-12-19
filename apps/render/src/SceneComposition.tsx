import { useEffect, useState, type FC } from "react";
import { flushSync } from "react-dom";
import { AbsoluteFill, Audio, continueRender, delayRender, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { SceneRenderer, loadLatexFonts, sceneUsesLatex, type SubtitleCue, type WordCue } from "@videomaker/animation";
import type { Scene } from "@videomaker/scene-dsl";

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
export const SceneComposition: FC<SceneCompositionProps> = ({ scene, audioSrc, subtitles, narrationCues }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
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
        />
      ) : null}
      {audioSrc ? <Audio src={staticFile(audioSrc)} /> : null}
    </AbsoluteFill>
  );
};
