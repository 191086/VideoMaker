import type { SceneAnimation } from "@videomaker/scene-dsl";
import type { WordCue } from "./subtitles";

/** 解析后的词级锚点。 */
export interface WordAnchor {
  text: string;
  offset: number;
}

/**
 * 解析 "word:梯度" / "word:梯度+0.3" / "word:梯度-0.2"。
 * 允许词本身包含 + / -，只把末尾的数字偏移当作偏移量。
 */
export function parseWordAnchor(at: string): WordAnchor | null {
  if (!at.startsWith("word:")) return null;
  const raw = at.slice(5).trim();
  if (!raw) return null;
  const match = raw.match(/^(.*?)([+-]\d+(?:\.\d+)?)?$/);
  if (!match) return null;
  const text = (match[1] ?? "").trim();
  const offset = match[2] ? Number(match[2]) : 0;
  if (!text) return null;
  return { text, offset: Number.isFinite(offset) ? offset : 0 };
}

/** 在词级时间戳里找包含锚点文本的第一条 cue。 */
export function findWordCue(cues: WordCue[] | undefined, text: string): WordCue | undefined {
  if (!cues || !text) return undefined;
  return cues.find((cue) => cue.text.includes(text));
}

/**
 * 把带 `at` 的动画窗口平移到真实语音时间。
 *
 * - `start/end` 仍然必填，定义动画时长与找不到锚点时的回退；
 * - 命中锚点后，整个窗口平移 `cue.start + offset - start`；
 * - 结果会移除 `at`，避免重复解析。
 */
export function resolveAnimationAnchors(
  animations: SceneAnimation[],
  cues: WordCue[] | undefined,
  duration?: number,
): SceneAnimation[] {
  if (!cues || cues.length === 0) return animations;
  return animations.map((animation) => {
    if (!animation.at) return animation;
    const anchor = parseWordAnchor(animation.at);
    if (!anchor) return animation;
    const cue = findWordCue(cues, anchor.text);
    if (!cue) return animation;
    const anchoredStart = cue.start + anchor.offset;
    const delta = anchoredStart - animation.start;
    let start = Math.max(0, animation.start + delta);
    let end = animation.end + delta;
    if (duration !== undefined) end = Math.min(duration, end);
    if (!(end > start)) end = start + 0.1;
    return { ...animation, start, end, at: undefined };
  });
}
