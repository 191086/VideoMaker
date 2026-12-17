import type { FC } from "react";
import { AbsoluteFill, Audio, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { SceneRenderer, type SubtitleCue } from "@videomaker/animation";
import type { Scene } from "@videomaker/scene-dsl";

export const FPS = 30;

export type SceneCompositionProps = {
  scene: Scene;
  /** 相对 apps/render/public 的音频路径，例如 `audio/shot_123.mp3`。 */
  audioSrc?: string;
  subtitles?: SubtitleCue[];
};

/**
 * 单个分镜的 Remotion 合成。
 * 与 web 画布预览使用同一个 SceneRenderer 与字幕层，仅时间来源不同：这里由 Remotion 帧号换算。
 */
export const SceneComposition: FC<SceneCompositionProps> = ({ scene, audioSrc, subtitles }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  return (
    <AbsoluteFill>
      <SceneRenderer scene={scene} time={frame / fps} width="100%" height="100%" subtitles={subtitles} />
      {audioSrc ? <Audio src={staticFile(audioSrc)} /> : null}
    </AbsoluteFill>
  );
};
