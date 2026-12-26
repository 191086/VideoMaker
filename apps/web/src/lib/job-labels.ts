/**
 * 后端任务进度 → 用户可读文案（纯逻辑，不依赖 React / fetch）。
 */

/**
 * 导出进度标签：后端两种口径语义不同——
 * 「渲染分镜 n/m：标题」出自逐镜准备阶段（配音 / payload / 缓存检查，n 是正在准备的 1-based 序号），
 * 「渲染分镜 n/m 完成」出自并行渲染阶段（n 是已渲染完的片段数，只数缓存未命中的）。
 * 前端按相位显示为「准备分镜 n/m · 标题」与「渲染分镜 n/m 完成」：两个阶段各有前缀，
 * 数字各自单调，不会出现 5/5 之后又回到 1/5 的假回退。
 */
export function renderStepLabel(step: string | null): string {
  if (!step) return "";
  const done = step.match(/^渲染分镜\s*(\d+\s*\/\s*\d+)\s*完成$/);
  if (done) return `渲染分镜 ${done[1]} 完成`;
  const preparing = step.match(/^渲染分镜\s*(\d+)\s*\/\s*(\d+)(?:\s*[:：]\s*(.*))?$/);
  if (preparing) {
    const title = (preparing[3] ?? "").trim();
    return title ? `准备分镜 ${preparing[1]}/${preparing[2]} · ${title}` : `准备分镜 ${preparing[1]}/${preparing[2]}`;
  }
  return step;
}

/** 配音中断（部分成功）后的警示提示：fresh 是本次新配好的镜数，after/total 是当前覆盖情况。 */
export function ttsResumeNotice(fresh: number, after: number, total: number): string {
  return fresh > 0
    ? `配音中断：本次新配好 ${fresh} 镜，当前共 ${after}/${total} 镜有配音；可再点「AI 配音」续跑（已完成的走缓存）。`
    : `配音失败，本次没有新配音。当前共 ${after}/${total} 镜有配音。`;
}
