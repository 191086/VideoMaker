import type { FC } from "react";
import { Composition } from "remotion";
import { sampleScene } from "@videomaker/animation";
import { parseScene, type Scene } from "@videomaker/scene-dsl";
import { FPS, SceneComposition, type SceneCompositionProps } from "./SceneComposition";

const defaultProps: SceneCompositionProps = { scene: sampleScene };

export const RemotionRoot: FC = () => {
  return (
    <Composition
      id="Scene"
      component={SceneComposition}
      fps={FPS}
      durationInFrames={Math.ceil(sampleScene.duration * FPS)}
      width={sampleScene.canvas.width}
      height={sampleScene.canvas.height}
      defaultProps={defaultProps}
      // 合成尺寸与时长由 Scene DSL 决定；--props 传入的 DSL 若不合法则直接报具体字段错误。
      calculateMetadata={({ props }) => {
        const result = parseScene(props.scene);
        if (!result.success) {
          const detail = result.issues.map((issue) => `  - ${issue.path}: ${issue.message}`).join("\n");
          throw new Error(`Scene DSL 校验失败：\n${detail}`);
        }
        if (props.audioSrc !== undefined && typeof props.audioSrc !== "string") {
          throw new Error("props.audioSrc 必须是字符串（相对 public 目录的路径）");
        }
        if (
          props.narrationCues !== undefined &&
          (!Array.isArray(props.narrationCues) ||
            props.narrationCues.some(
              (cue) =>
                typeof cue !== "object" ||
                cue === null ||
                typeof cue.start !== "number" ||
                typeof cue.end !== "number" ||
                typeof cue.text !== "string",
            ))
        ) {
          throw new Error("props.narrationCues 必须是 {start,end,text} 数组");
        }
        const scene: Scene = result.data;
        return {
          durationInFrames: Math.ceil(scene.duration * FPS),
          fps: FPS,
          width: scene.canvas.width,
          height: scene.canvas.height,
        };
      }}
    />
  );
};
