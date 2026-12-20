import type { ElementComponent } from '../registry';
import type { DesignTokens } from '../tokens';

/**
 * iou_demo —— IoU 交并比演示
 * 预测框 / 真实框两矩形叠加绘制，交集区域高亮，底部数值条呈现 IoU。
 * 画面是 time 与 state 的纯函数：无随机数、无当前时间、无外部副作用，SSR 安全。
 */
interface IouDemoElementProps {
  width?: number;               // 元素盒宽（baseProps）
  height?: number;              // 元素盒高（baseProps）
  predX?: number;               // 预测框左上角 x（0–1，缺省 0.35）
  predY?: number;               // 预测框左上角 y（0–1，缺省 0.30）
  predW?: number;               // 预测框宽（0–1，缺省 0.40）
  predH?: number;               // 预测框高（0–1，缺省 0.40）
  gtX?: number;                 // 真实框左上角 x（0–1，缺省 0.20）
  gtY?: number;                 // 真实框左上角 y（0–1，缺省 0.45）
  gtW?: number;                 // 真实框宽（0–1，缺省 0.40）
  gtH?: number;                 // 真实框高（0–1，缺省 0.40）
  predLabel?: string;           // 预测框标签（缺省 预测框 Pred）
  gtLabel?: string;             // 真实框标签（缺省 真实框 GT）
  iouLabel?: string;            // 数值条标签（缺省 IoU）
  iouValue?: number;            // 覆盖自动计算的 IoU（0–1）
  intersectionOpacity?: number; // 交集填充不透明度（0–1，缺省 0.35）
  predColor?: string;           // 预测框颜色：令牌名或 #RRGGBB（缺省 warning）
  gtColor?: string;             // 真实框颜色：令牌名或 #RRGGBB（缺省 success）
  intersectionColor?: string;   // 交集颜色：令牌名或 #RRGGBB（缺省 primary）
}

/** 允许的动画状态通道 */
interface IouAnimState {
  x?: number;
  y?: number;
  scale?: number;
  opacity?: number;
  draw?: number;
  text?: number;
}

const clamp01 = (v: number): number => Math.min(1, Math.max(0, v));

/** 颜色解析：设计令牌名或 #RRGGBB，缺省回落到令牌 */
const resolveColor = (value: string | undefined, fallback: string, tokens: DesignTokens): string => {
  if (!value) return fallback;
  if (value.startsWith('#')) return value;
  const table: Record<string, string> = {
    primary: tokens.color.primary,
    accent: tokens.color.accent,
    warm: tokens.color.warm,
    warmLight: tokens.color.warmLight,
    blue: tokens.color.blue,
    text: tokens.color.text,
    muted: tokens.color.muted,
    label: tokens.color.label,
    border: tokens.color.border,
    background: tokens.color.background,
    panel: tokens.color.panel,
    danger: tokens.color.danger,
  };
  return table[value] ?? fallback;
};

export const IouDemo: ElementComponent<'iou_demo'> = ({ element, state, tokens }) => {
  const p = (element.props ?? {}) as IouDemoElementProps;
  const s = (state ?? {}) as IouAnimState;

  // 动画状态：draw=框沿描边画出 / opacity=整体与交集淡入 / text=数值滚动；缺省即完成态
  const draw = clamp01(s.draw ?? 1);
  const fade = clamp01(s.opacity ?? 1);
  const textProgress = clamp01(s.text ?? 1);

  // —— 盒尺寸与布局（间距 / 字号 / 描边 / 圆角全部取自令牌）——
  const W = p.width ?? 360;
  const H = p.height ?? 260;
  const pad = tokens.space.md;
  const labelFont = tokens.type.body;
  const trackH = tokens.space.sm;
  const barArea = tokens.space.sm + labelFont + tokens.space.xs + trackH; // 底部数值条区高度
  const sceneX = pad;
  const sceneY = pad;
  const sceneW = Math.max(0, W - pad * 2);
  const sceneH = Math.max(0, H - pad * 2 - barArea);
  const sceneBottom = sceneY + sceneH;

  // —— 两框（归一化坐标 → 盒内像素）——
  const pred = { x: p.predX ?? 0.35, y: p.predY ?? 0.3, w: p.predW ?? 0.4, h: p.predH ?? 0.4 };
  const gt = { x: p.gtX ?? 0.2, y: p.gtY ?? 0.45, w: p.gtW ?? 0.4, h: p.gtH ?? 0.4 };
  const toBox = (b: { x: number; y: number; w: number; h: number }) => ({
    x: sceneX + b.x * sceneW,
    y: sceneY + b.y * sceneH,
    w: b.w * sceneW,
    h: b.h * sceneH,
  });
  const predBox = toBox(pred);
  const gtBox = toBox(gt);

  // —— IoU：确定性几何计算，可被 iouValue 覆盖 ——
  const ix1 = Math.max(pred.x, gt.x);
  const iy1 = Math.max(pred.y, gt.y);
  const ix2 = Math.min(pred.x + pred.w, gt.x + gt.w);
  const iy2 = Math.min(pred.y + pred.h, gt.y + gt.h);
  const iw = Math.max(0, ix2 - ix1);
  const ih = Math.max(0, iy2 - iy1);
  const inter = iw * ih;
  const union = pred.w * pred.h + gt.w * gt.h - inter;
  const iouShown = clamp01(p.iouValue ?? (union > 0 ? inter / union : 0));
  const interBox = { x: sceneX + ix1 * sceneW, y: sceneY + iy1 * sceneH, w: iw * sceneW, h: ih * sceneH };

  // —— 颜色（只经令牌或透传的 #RRGGBB）——
  const predColor = resolveColor(p.predColor, tokens.color.warm, tokens);
  const gtColor = resolveColor(p.gtColor, tokens.color.accent, tokens);
  const interColor = resolveColor(p.intersectionColor, tokens.color.primary, tokens);
  const intersectionOpacity = clamp01(p.intersectionOpacity ?? 0.35);
  const tint = intersectionOpacity * 0.35; // 框体浅填充与交集同源，保持克制

  // draw<1 时用虚线偏移实现沿边框画出
  const drawStroke = (w: number, h: number): { strokeDasharray?: number; strokeDashoffset?: number } =>
    draw >= 1 ? {} : { strokeDasharray: 2 * (w + h), strokeDashoffset: 2 * (w + h) * (1 - draw) };

  // 标签位置（钳制在场景区内）
  const predLabelX = Math.min(predBox.x + predBox.w, sceneX + sceneW);
  const predLabelY = Math.max(sceneY + labelFont, predBox.y - tokens.space.xs);
  const gtLabelX = Math.max(gtBox.x, sceneX);
  const gtLabelY = Math.min(sceneBottom - tokens.space.xs, gtBox.y + gtBox.h + labelFont);
  const gtDash = `${tokens.stroke.medium * 3} ${tokens.stroke.medium * 2}`;

  // —— 底部 IoU 数值条 ——
  const barRowY = sceneBottom + tokens.space.sm;
  const trackY = barRowY + labelFont + tokens.space.xs;
  const fillW = sceneW * iouShown * draw;
  const valueText = (iouShown * textProgress).toFixed(2);

  return (
    <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} role='img' aria-label='IoU 交并比演示'>
      {/* 场景面板 */}
      <rect x={sceneX} y={sceneY} width={sceneW} height={sceneH} rx={tokens.radius.box}
        fill={tokens.color.panel} stroke={tokens.color.border} strokeWidth={tokens.stroke.fine} />

      {/* 真实框：浅填充 + 虚线描边 */}
      <rect x={gtBox.x} y={gtBox.y} width={gtBox.w} height={gtBox.h} fill={gtColor} fillOpacity={tint} opacity={fade} />
      <rect x={gtBox.x} y={gtBox.y} width={gtBox.w} height={gtBox.h} fill='none' stroke={gtColor}
        strokeWidth={tokens.stroke.medium} strokeDasharray={draw >= 1 ? gtDash : undefined}
        opacity={fade} {...drawStroke(gtBox.w, gtBox.h)} />

      {/* 预测框：浅填充 + 实线描边 */}
      <rect x={predBox.x} y={predBox.y} width={predBox.w} height={predBox.h} fill={predColor} fillOpacity={tint} opacity={fade} />
      <rect x={predBox.x} y={predBox.y} width={predBox.w} height={predBox.h} fill='none' stroke={predColor}
        strokeWidth={tokens.stroke.medium} opacity={fade} {...drawStroke(predBox.w, predBox.h)} />

      {/* 交集高亮 */}
      {interBox.w > 0 && interBox.h > 0 && (
        <rect x={interBox.x} y={interBox.y} width={interBox.w} height={interBox.h}
          fill={interColor} fillOpacity={intersectionOpacity} opacity={fade} />
      )}

      {/* 两框标签 */}
      <text x={predLabelX} y={predLabelY} textAnchor='end' fontSize={labelFont} fill={predColor} opacity={fade}>
        {p.predLabel ?? '预测框 Pred'}
      </text>
      <text x={gtLabelX} y={gtLabelY} textAnchor='start' fontSize={labelFont} fill={gtColor} opacity={fade}>
        {p.gtLabel ?? '真实框 GT'}
      </text>

      {/* 数值行：标签居左，IoU 值居右（随 text 状态滚动） */}
      <text x={sceneX} y={barRowY + labelFont} fontSize={labelFont} fill={tokens.color.muted}>
        {p.iouLabel ?? 'IoU'}
      </text>
      <text x={sceneX + sceneW} y={barRowY + labelFont} textAnchor='end' fontSize={labelFont} fill={tokens.color.text}>
        {valueText}
      </text>

      {/* 数值条：轨道 + 按 draw 生长的填充 */}
      <rect x={sceneX} y={trackY} width={sceneW} height={trackH} rx={trackH / 2}
        fill={tokens.color.background} stroke={tokens.color.border} strokeWidth={tokens.stroke.fine} />
      {fillW > 0 && (
        <rect x={sceneX} y={trackY} width={fillW} height={trackH} rx={Math.min(trackH / 2, fillW / 2)}
          fill={interColor} opacity={fade} />
      )}
    </svg>
  );
};

export default IouDemo;
