import type { CSSProperties, ReactNode } from "react";
import { entranceStyle, type SceneTransition } from "./transitions";

interface SceneEntranceProps {
  /** 场景的 transition；none 时原样透传 children。 */
  transition: SceneTransition | null | undefined;
  /** 场景时间（秒）：入场动效只在前 transition.duration 秒内出现。 */
  time: number;
  /** 黑场的颜色（设计令牌）：新画面入场时叠在它上面。 */
  backdrop: string;
  /** 圆角（与场景画布一致）：黑场随画布一起裁圆角，入场前后四角看到的是同一种背景。 */
  radius?: CSSProperties["borderRadius"];
  children: ReactNode;
}

/**
 * 预览里的场景入场：把整个场景包在一层上，按 transition 施加入场动效。
 * 子元素铺满这一层（position: absolute; inset: 0 的定位上下文由这里提供）。
 */
export function SceneEntrance({ transition, time, backdrop, radius, children }: SceneEntranceProps) {
  const stage: CSSProperties = {
    position: "absolute",
    inset: 0,
    overflow: "hidden",
    background: backdrop,
    borderRadius: radius,
  };
  const style = entranceStyle(transition, time);
  if (style === null) {
    return (
      <div data-entrance="none" style={stage}>
        {children}
      </div>
    );
  }
  return (
    <div data-entrance={transition?.type ?? "none"} style={stage}>
      <div style={{ position: "absolute", inset: 0, ...style }}>{children}</div>
    </div>
  );
}
