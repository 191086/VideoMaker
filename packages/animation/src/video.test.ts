import assert from "node:assert/strict";
import { test } from "node:test";
import { MEDIA_SCHEME, isMediaRef, mediaFileName, mediaKeyOf, resolveSceneMedia, videoOverlayBox, videoTimeAt } from "./video.ts";
import type { ResolvedScene } from "./tokens.ts";
import type { ElementOf } from "@videomaker/scene-dsl";
import type { ElementState } from "./state.ts";

const video = (props: Partial<ElementOf<"video">["props"]> = {}): ElementOf<"video"> => ({
  id: "clip",
  type: "video",
  props: { x: 100, y: 400, width: 880, height: 620, src: "media://manim/gd/abc.mp4", fit: "contain", startAt: 0, ...props },
});
const rest: ElementState = { x: 100, y: 400, scale: 1, opacity: 1, highlight: 0, draw: 1 };
const canvas = { width: 1080, height: 1920 };

test("媒体引用：media:// 前缀识别、取 key 与落成文件名", () => {
  assert.equal(MEDIA_SCHEME, "media://");
  assert.equal(isMediaRef("media://manim/gd/abc.mp4"), true);
  assert.equal(isMediaRef("https://example.com/a.mp4"), false);
  assert.equal(isMediaRef(undefined), false);
  assert.equal(mediaKeyOf("media://manim/gd/abc.mp4"), "manim/gd/abc.mp4");
  assert.equal(mediaKeyOf("https://example.com/a.mp4"), "https://example.com/a.mp4");
  assert.equal(mediaFileName("manim/gd/abc.mp4"), "manim__gd__abc.mp4");
  assert.equal(mediaFileName("assets/图 1.png"), "assets__图_1.png");
  // 落成的文件名不会逃出静态目录，也不会撞上路径分隔符。
  assert.equal(mediaFileName("../../etc/passwd").includes("/"), false);
});

test("视频层盒子与 SVG 元素变换对应：位置是画布百分比，位移是自身尺寸百分比，缩放以中心为原点", () => {
  const idle = videoOverlayBox(video(), rest, canvas);
  assert.equal(idle.left, `${(100 / 1080) * 100}%`);
  assert.equal(idle.top, `${(400 / 1920) * 100}%`);
  assert.equal(idle.width, `${(880 / 1080) * 100}%`);
  assert.equal(idle.height, `${(620 / 1920) * 100}%`);
  assert.equal(idle.transform, "translate(0% 0%) scale(1)");
  assert.equal(idle.opacity, 1);

  // 向右移 88px（自身宽度的 10%）、向上移 62px（自身高度的 10%），放大 1.5 倍，半透明。
  const moved = videoOverlayBox(video(), { ...rest, x: 188, y: 338, scale: 1.5, opacity: 0.5 }, canvas);
  assert.equal(moved.transform, "translate(10% -10%) scale(1.5)");
  assert.equal(moved.opacity, 0.5);
});

test("场景时间对齐视频时间：场景 0 秒对应视频 startAt 秒", () => {
  assert.equal(videoTimeAt(0, 1.5), 1.5);
  assert.equal(videoTimeAt(2, 1.5), 3.5);
  assert.equal(videoTimeAt(0, -0.3), 0);
});

test("媒体地址解析只作用于 image / video 的 src，且不修改输入场景", () => {
  const scene = {
    canvas: { width: 1080, height: 1920, background: "#0E1116" },
    elements: [
      video(),
      { id: "img", type: "image", props: { x: 0, y: 0, width: 10, height: 10, src: "media://assets/p.png", fit: "contain" as const } },
      { id: "t", type: "text", props: { x: 0, y: 0, width: 10, height: 10, text: "media://不是地址" } },
    ],
  } as unknown as ResolvedScene;
  const resolve = (src: string) => (isMediaRef(src) ? `http://api/${mediaKeyOf(src)}` : src);
  const resolved = resolveSceneMedia(scene, resolve);
  const [clip, img, text] = resolved.elements;
  assert.equal(clip.type === "video" && clip.props.src, "http://api/manim/gd/abc.mp4");
  assert.equal(img.type === "image" && img.props.src, "http://api/assets/p.png");
  assert.equal(text.type === "text" && text.props.text, "media://不是地址");
  assert.equal(scene.elements[0]?.type === "video" && scene.elements[0].props.src, "media://manim/gd/abc.mp4");
  // 没有解析函数时原样返回同一个对象。
  assert.equal(resolveSceneMedia(scene, undefined), scene);
});
