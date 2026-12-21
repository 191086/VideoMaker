import "./builtins";

export { SceneRenderer } from "./SceneRenderer";
export type { SceneRendererProps } from "./SceneRenderer";
export { translateElement, resizeElement, resizeFromCorner, RESIZE_CURSORS } from "./edit";
export type { Point, ElementBox, Corner } from "./edit";
export { SubtitleLayer, activeCue } from "./subtitles";
export type { SubtitleCue, WordCue } from "./subtitles";
export { highlightSegments, anyHit } from "./subtitle-style";
export type { SubtitleStyle, HighlightSpan } from "./subtitle-style";
export { registerElement, getElementComponent, listElementComponents, elementBounds } from "./registry";
export type { ElementComponent, ElementComponentProps } from "./registry";
export { expandLayout, resolveSceneForRender, clampToSafeArea, validateLayout } from "./layouts";
export type { LayoutExpansion, LayoutIssue } from "./layouts";
export { parseWordAnchor, findWordCue, resolveAnimationAnchors } from "./anchors";
export type { WordAnchor } from "./anchors";
export { resolveElementState } from "./state";
export type { ElementState } from "./state";
export { resolveCameraView, viewBoxOf, cameraSubtitleTransform, applyMotionOverrides } from "./motion";
export type { CameraView } from "./motion";
export {
  detectFormulaFormat,
  resolveFormulaFormat,
  renderLatex,
  latexError,
  sceneUsesLatex,
  loadLatexFonts,
  latexPlainText,
  KATEX_FONT_FAMILIES,
} from "./formula";
export type { LatexRender } from "./formula";
export { isMediaRef, mediaKeyOf, mediaFileName, videoOverlayBox, videoTimeAt, resolveSceneMedia, MEDIA_SCHEME } from "./video";
export { HtmlVideo, VideoTimeContext } from "./video-context";
export { entranceProgress, entranceStyle, transitionSeconds, TRANSITION_DEFAULT_SECONDS } from "./transitions";
export type { SceneTransition } from "./transitions";
export { SceneEntrance } from "./entrance";
export type { VideoRenderer, VideoSource } from "./video-context";
export { clamp, clamp01, rawProgress, lerp, applyEasing, progressOf } from "./timing";
export { splitLines, formatNumber, measureEm, measureTextWidth, fitFontSize, niceStep, tickValues } from "./draw";
export { sampleScene } from "./sample-scene";
export { BASE_TOKENS, resolveTokens } from "./theme";
export { createTokens, canvasOfFrame, frameOfCanvas, resolveColor, resolveFontSize, resolveSceneTokens } from "./tokens";
export type { DesignTokens, RawTokens, ResolvedElement, ResolvedScene } from "./tokens";
