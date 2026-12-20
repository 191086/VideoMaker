export interface Box {
  x: number;
  y: number;
  width: number;
  height: number;
}

/**
 * 图片在元素盒里实际显示的画面：按 fit 与图片宽高比（宽 / 高）缩放后居中。
 * 没给宽高比时当作图片铺满元素盒（与 SVG `<image>` 的 preserveAspectRatio 行为一致）。
 * cover 下画面会比元素盒大，超出部分由组件裁掉。
 */
export function imageContentBox(width: number, height: number, fit: "contain" | "cover", aspectRatio?: number): Box {
  const ratio = aspectRatio !== undefined && aspectRatio > 0 ? aspectRatio : width / height;
  // 以「宽高比 × 1」的原始尺寸求缩放倍数：contain 取放进盒子的那一侧，cover 取盖满盒子的那一侧。
  const scale = fit === "cover" ? Math.max(width / ratio, height) : Math.min(width / ratio, height);
  const drawWidth = ratio * scale;
  const drawHeight = scale;
  return { x: (width - drawWidth) / 2, y: (height - drawHeight) / 2, width: drawWidth, height: drawHeight };
}

export interface AnnotationFrame {
  /** 左上角为原点、相对图片画面的位置（0~1）。 */
  x: number;
  y: number;
  /** 标注框的宽高（相对画面）；省略时是点标记。 */
  width?: number;
  height?: number;
}

export interface AnnotationBox extends Box {
  /** true：没有给出宽高，按点标记画（以 (x, y) 为中心的正方形）。 */
  point: boolean;
}

/**
 * 标注框在元素局部坐标里的位置：相对画面的比例换算成像素，(x, y) 是框的左上角。
 * 只给了一边时按像素正方形补全另一边（不是画面的同一比例）；都没给时是以 (x, y) 为中心、边长 markerSize 的点标记。
 */
export function annotationBox(frame: AnnotationFrame, content: Box, markerSize: number): AnnotationBox {
  const left = content.x + frame.x * content.width;
  const top = content.y + frame.y * content.height;
  const width = (frame.width ?? 0) * content.width;
  const height = (frame.height ?? 0) * content.height;
  if (width > 0 && height > 0) return { x: left, y: top, width, height, point: false };
  if (width > 0 || height > 0) {
    const side = Math.max(width, height);
    return { x: left, y: top, width: side, height: side, point: false };
  }
  return { x: left - markerSize / 2, y: top - markerSize / 2, width: markerSize, height: markerSize, point: true };
}

/**
 * 标注文字底板的位置：默认贴在标注框上方居中，顶上放不下就放到下方；左右夹在元素盒内。
 * (bx, by) 是标注框，(labelWidth, labelHeight) 是底板大小。
 */
export function labelPosition(
  box: Box,
  labelWidth: number,
  labelHeight: number,
  gap: number,
  elementWidth: number,
): { x: number; y: number } {
  const x = Math.min(Math.max(box.x + box.width / 2 - labelWidth / 2, 0), Math.max(0, elementWidth - labelWidth));
  const above = box.y - labelHeight - gap;
  return { x, y: above < 0 ? box.y + box.height + gap : above };
}
