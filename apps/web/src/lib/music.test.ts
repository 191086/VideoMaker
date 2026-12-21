import assert from "node:assert/strict";
import { test } from "node:test";
import { bgmSourceTime, musicVolumeAt } from "./music.ts";

const music = { key: "assets/a.mp3", volume: 0.5, fadeIn: 2, fadeOut: 4, trimStart: 0, trimEnd: null, loop: true };

test("预览音量包络与成片的 afade 一致：线性淡入淡出，其余恒定", () => {
  assert.equal(musicVolumeAt(0, music, 60), 0);
  assert.equal(musicVolumeAt(1, music, 60), 0.25);
  assert.equal(musicVolumeAt(2, music, 60), 0.5);
  assert.equal(musicVolumeAt(30, music, 60), 0.5);
  // 淡出对齐片尾：56s 开始线性降到 0。
  assert.equal(musicVolumeAt(56, music, 60), 0.5);
  assert.equal(musicVolumeAt(58, music, 60), 0.25);
  assert.equal(musicVolumeAt(60, music, 60), 0);
  assert.equal(musicVolumeAt(61, music, 60), 0);
  // 没设淡入淡出时音量恒定；音量本身也参与缩放。
  const plain = { ...music, fadeIn: 0, fadeOut: 0, volume: 0.3 };
  assert.equal(musicVolumeAt(10, plain, 60), 0.3);
});

test("预览的 BGM 播放位置按裁剪段循环，不循环时停在段尾", () => {
  const trimmed = { ...music, trimStart: 10, trimEnd: 30 };
  assert.equal(bgmSourceTime(0, trimmed, 90), 10);
  assert.equal(bgmSourceTime(5, trimmed, 90), 15);
  // 段长 20：第 25 秒已经循环回段首 + 5。
  assert.equal(bgmSourceTime(25, trimmed, 90), 15);
  // 不循环：播到段尾就停在那里。
  const once = { ...trimmed, loop: false };
  assert.equal(bgmSourceTime(5, once, 90), 15);
  assert.equal(bgmSourceTime(50, once, 90), 30);
  // 没设裁剪：整段素材。
  assert.equal(bgmSourceTime(7, music, 90), 7);
});
