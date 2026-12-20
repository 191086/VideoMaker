import assert from "node:assert/strict";
import { test } from "node:test";
import { ASSET_ACCEPT, ASSET_RULES, assetAspectRatio, assetElement, assetKindOf, describeAsset, formatBytes, uploadProblem } from "./assets.ts";
import type { Asset } from "./types.ts";

const MiB = 1024 * 1024;
// 1080×1920 竖屏画布的安全区（与设计令牌一致）：左右 60，上 140，下 1480。
const CANVAS = { width: 1080, height: 1920, safeArea: { left: 60, right: 60, top: 140, bottom: 1480 } };

function asset(patch: Partial<Asset>): Asset {
  return {
    id: "a1",
    project_id: "p1",
    kind: "image",
    name: "图.png",
    src: "media://assets/p1/t_图.png",
    thumb_url: null,
    content_type: "image/png",
    size: 2048,
    width: 640,
    height: 480,
    duration: null,
    created_at: "2026-12-19T00:00:00Z",
    ...patch,
  };
}

test("按后缀判断素材种类，大小写不敏感", () => {
  assert.equal(assetKindOf({ name: "A.PNG", size: 1 }), "image");
  assert.equal(assetKindOf({ name: "clip.MOV", size: 1 }), "video");
  assert.equal(assetKindOf({ name: "voice.m4a", size: 1 }), "audio");
  assert.equal(assetKindOf({ name: "logo.svg", size: 1 }), null);
  assert.equal(assetKindOf({ name: "no-extension", size: 1 }), null);
  // accept 列表与规则表一致。
  for (const kind of Object.keys(ASSET_RULES) as (keyof typeof ASSET_RULES)[]) {
    for (const suffix of ASSET_RULES[kind].suffixes) assert.ok(ASSET_ACCEPT.includes(`.${suffix}`));
  }
});

test("上传前拦下不支持的格式、超限与空文件", () => {
  assert.equal(uploadProblem({ name: "a.png", size: 1024 }), null);
  assert.equal(uploadProblem({ name: "a.mp4", size: 200 * MiB }), null);
  assert.match(uploadProblem({ name: "a.exe", size: 1024 })!, /不支持的格式.*图片 \.png/);
  assert.match(uploadProblem({ name: "a.jpg", size: 15 * MiB + 1 })!, /超过图片的大小上限 15 MB/);
  assert.match(uploadProblem({ name: "a.mp3", size: 31 * MiB })!, /超过音频的大小上限 30 MB/);
  assert.equal(uploadProblem({ name: "a.png", size: 0 }), "文件是空的");
});

test("展示文案：尺寸、时长与文件大小", () => {
  assert.equal(formatBytes(512), "512 B");
  assert.equal(formatBytes(2048), "2 KB");
  assert.equal(formatBytes(3.5 * MiB), "3.5 MB");
  assert.equal(formatBytes(120 * MiB), "120 MB");
  assert.equal(describeAsset(asset({})), "640×480 · 2 KB");
  assert.equal(describeAsset(asset({ kind: "video", width: 1280, height: 720, duration: 75.4, size: 70 * MiB })), "1280×720 · 01:15 · 70 MB");
  assert.equal(describeAsset(asset({ kind: "audio", width: null, height: null, duration: 9.2 })), "00:09 · 2 KB");
  assert.equal(describeAsset(asset({ width: null, height: null })), "2 KB");
});

function element(...args: Parameters<typeof assetElement>) {
  return assetElement(...args).element;
}

test("插入画布：安全区内水平居中，按原始宽高比缩放", () => {
  // 可用宽 1080-60-60 = 960，安全区高 1480-140 = 1340，素材高度上限 670。
  const wide = element(asset({ width: 1920, height: 1080 }), CANVAS, [], 0x1a2b);
  assert.deepEqual(wide, {
    id: "image_1a2b",
    type: "image",
    // 元素盒按 16:9 放置，同时带上图片自己的宽高比（图上标注按它定位）。
    props: { x: 60, y: 140, width: 960, height: 540, src: "media://assets/p1/t_图.png", fit: "contain", aspectRatio: 1.7778 },
  });
  // 竖图：受高度上限限制，宽度按比例收窄，仍然水平居中。
  const tall = element(asset({ width: 480, height: 1600 }), CANVAS, [], 7);
  assert.deepEqual([tall.props.y, tall.props.height, tall.props.width], [140, 670, 201]);
  assert.ok(Math.abs(tall.props.x + tall.props.width / 2 - CANVAS.width / 2) <= 1);
  // 没有尺寸信息时按 16:9；视频素材生成 video 元素。
  const unknown = element(asset({ kind: "video", width: null, height: null }), CANVAS, [], 255);
  assert.equal(unknown.type, "video");
  assert.deepEqual([unknown.props.width, unknown.props.height], [960, 540]);
  // 视频没有 aspectRatio 字段。
  assert.equal("aspectRatio" in unknown.props, false);
  // id 不与现有元素冲突。
  const taken = element(asset({}), CANVAS, [{ id: "image_00ff", x: 0, y: 1500, width: 10, height: 10 }, { id: "image_00ff_1", x: 0, y: 1500, width: 10, height: 10 }], 255);
  assert.equal(taken.id, "image_00ff_2");
  // 没有尺寸信息的图片不带 aspectRatio（当作铺满元素盒）。
  const unsized = element(asset({ width: null, height: null }), CANVAS, [], 3);
  assert.equal("aspectRatio" in unsized.props, false);
  assert.equal(assetAspectRatio({ width: 640, height: 480 }), 1.3333);
  assert.equal(assetAspectRatio({ width: null, height: 480 }), undefined);
  assert.equal(assetAspectRatio({}), undefined);
  assert.throws(() => assetElement(asset({ kind: "audio", width: null, height: null }), CANVAS), /音频素材/);
});

test("插入画布：避开已有元素，放不下就贴着标题下方缩小", () => {
  // 标题块占 300→480，说明文字占 940→1080，中间只有 460 高：4:3 的素材原尺寸（893×670）放不下。
  const hero = [
    { id: "headline", x: 80, y: 300, width: 920, height: 180 },
    { id: "sub", x: 80, y: 940, width: 920, height: 140 },
  ];
  const { element: placed, placement } = assetElement(asset({}), CANVAS, hero, 1);
  // 缩四档后贴着标题下方放下：与两个元素都不相交，也没有盖住它们。
  assert.deepEqual([placed.props.x, placed.props.y, placed.props.width, placed.props.height], [272, 496, 536, 402]);
  assert.equal(placement, "shrunk");
  for (const box of hero) {
    const noOverlap =
      placed.props.x + placed.props.width <= box.x ||
      placed.props.x >= box.x + box.width ||
      placed.props.y + placed.props.height <= box.y ||
      placed.props.y >= box.y + box.height;
    assert.ok(noOverlap, `与 ${box.id} 重叠`);
  }
  // 宽高比保持不变（4:3 的素材），仍在安全区内。
  assert.ok(Math.abs(placed.props.width / placed.props.height - 4 / 3) < 0.01);
  assert.ok(placed.props.y >= CANVAS.safeArea.top && placed.props.y + placed.props.height <= CANVAS.safeArea.bottom);

  // 标题下方空间足够时不缩小：自上而下第一个不碰标题的位置（标题底边 320，网格点 332）。
  const roomy = [{ id: "title", x: 80, y: 200, width: 920, height: 120 }];
  const full = assetElement(asset({}), CANVAS, roomy, 2);
  assert.deepEqual([full.element.props.x, full.element.props.y, full.element.props.width, full.element.props.height], [94, 332, 893, 670]);
  assert.equal(full.placement, "full");
  // 只缩一档也放得下：尺寸够用，不算「缩着放」，不提示用户。
  const oneStep = [
    { id: "title", x: 80, y: 200, width: 920, height: 270 },
    { id: "sub", x: 80, y: 1080, width: 920, height: 140 },
  ];
  const slight = assetElement(asset({}), CANVAS, oneStep, 2);
  assert.deepEqual([slight.element.props.x, slight.element.props.y, slight.element.props.width, slight.element.props.height], [147, 476, 786, 590]);
  assert.equal(slight.placement, "full");
  // 底边落在两个网格点之间、再往下就出界时，靠「紧贴底边」的候选位置放下。
  const tight = [
    { id: "a", x: 60, y: 140, width: 960, height: 340 },
    { id: "b", x: 60, y: 1000, width: 960, height: 200 },
  ];
  const snug = assetElement(asset({ width: 960, height: 480 }), CANVAS, tight, 4);
  // a 的底边是 480：网格点 476 会碰到它，下一个网格点是 500；「紧贴底边」的 496 更靠上，先被选中。
  assert.deepEqual([snug.element.props.y, snug.element.props.width, snug.element.props.height], [496, 960, 480]);
  assert.equal(snug.placement, "full");

  // 整个安全区都被占着：缩到看不清也放不下，回到安全区中央，叠在内容上。
  const covered = [{ id: "full", x: 60, y: 140, width: 960, height: 1340 }];
  const fallback = assetElement(asset({}), CANVAS, covered, 3);
  assert.deepEqual([fallback.element.props.x, fallback.element.props.y, fallback.element.props.width, fallback.element.props.height], [94, 475, 893, 670]);
  assert.equal(fallback.placement, "overlay");
});

test("插入画布：文字元素的盒子按盒子算，与布局检查同一口径", () => {
  // 版式原型给标题预留的盒子往往比文字高。这里同样按盒子避让：布局检查（validateLayout）按盒子判断重叠，
  // 文字在盒子里垂直居中，按「估算的文字高度」找空位会真的盖住文字、还会被检查报重叠。
  // hero_statement 版式：标题上方是片名与引导语，下方是分隔线与说明，排得很满。
  const scene = [
    { id: "title", x: 80, y: 220, width: 920, height: 90 },
    { id: "kicker", x: 80, y: 330, width: 920, height: 48 },
    { id: "headline", x: 80, y: 390, width: 920, height: 600 },
    { id: "rule", x: 440, y: 1000, width: 200, height: 4 },
    { id: "sub", x: 120, y: 1030, width: 840, height: 280 },
  ];
  const { element: placed, placement } = assetElement(asset({ width: 1920, height: 1080 }), CANVAS, scene, 9);
  // 16:9 的素材：安全区里最大的空位是说明文字下方（1310→1480，170 高），只能缩着放。
  // 缩小的档位是离散的：171 高的那一档已经放不下，再缩一档是 150 高，落在网格点 1316 上。
  assert.deepEqual([placed.props.x, placed.props.y, placed.props.width, placed.props.height], [407, 1316, 267, 150]);
  assert.equal(placement, "shrunk");
  assert.ok(placed.props.y >= 1030 + 280, "不该压到说明文字");
});
