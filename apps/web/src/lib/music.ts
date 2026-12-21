/**
 * 背景音乐的预览参数（PRD §5.7.3）：与 apps/api/app/core/music.py 的混音参数同一口径。
 * 成片由 FFmpeg（afade）合成，预览端在播放器里按同一组数值逐帧算音量、校正循环位置。
 */

export interface MusicData {
  /** 音频素材的对象 key（裸 key；预览经 /api/media/{key} 取流）。 */
  key: string;
  /** 音量（0~1）。 */
  volume: number;
  /** 淡入 / 淡出（秒）。 */
  fadeIn: number;
  fadeOut: number;
  /** 裁剪段（秒）：trimEnd 缺省到素材末尾。 */
  trimStart: number;
  trimEnd?: number | null;
  /** BGM 段比片长短时循环铺满（默认 true）。 */
  loop: boolean;
}

/** 某一时刻 BGM 的音量：线性淡入 / 淡出（与 FFmpeg afade 的线性包络一致），其余时间恒定。 */
export function musicVolumeAt(time: number, music: MusicData, total: number): number {
  const { volume, fadeIn, fadeOut } = music;
  if (time < 0 || (total > 0 && time >= total)) return 0;
  let gain = 1;
  if (fadeIn > 0 && time < fadeIn) gain = Math.min(gain, time / fadeIn);
  if (fadeOut > 0 && total > 0 && time > total - fadeOut) {
    gain = Math.min(gain, (total - time) / fadeOut);
  }
  return Math.max(0, Math.min(1, volume * gain));
}

/** 视频时间轴上某一刻，BGM 音频文件里应该在的位置（裁剪段内；循环时按段长取模）。 */
export function bgmSourceTime(time: number, music: MusicData, sourceDuration: number): number {
  const start = music.trimStart ?? 0;
  const end = music.trimEnd ?? sourceDuration;
  const segment = end - start;
  if (segment <= 0) return start;
  if (!music.loop) return start + Math.min(time, segment);
  return start + (time % segment);
}
