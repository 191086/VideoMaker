import type { ElementComponent } from "../registry";
import { MultilineText, arrowHead, rectBorderPoint } from "../draw";
import type { DesignTokens } from "../tokens";
import type { ElementOf } from "@videomaker/scene-dsl";

type FlowNode = ElementOf<"flowchart">["props"]["nodes"][number];
type FlowEdge = ElementOf<"flowchart">["props"]["edges"][number];

/** 流程图连线箭头头部的长度。 */
const EDGE_HEAD_LENGTH = 16;

function NodeRect({ node, stroke, fill, tokens }: { node: FlowNode; stroke: string; fill: string; tokens: DesignTokens }) {
  const fontSize = Math.max(
    tokens.type.nodeMin,
    Math.min(tokens.type.callout, Math.min(node.width / (Math.max(node.label.length, 1) * 1.05), node.height * 0.45)),
  );
  return (
    <g>
      <rect
        x={node.x}
        y={node.y}
        width={node.width}
        height={node.height}
        rx={Math.min(tokens.radius.chip, node.height * 0.2)}
        fill={fill}
        stroke={stroke}
        strokeWidth={tokens.stroke.medium}
      />
      <MultilineText
        x={node.x + node.width / 2}
        y={node.y + node.height / 2 + fontSize * 0.35}
        text={node.label}
        fontSize={fontSize}
        maxWidth={node.width * 0.86}
        fill={tokens.color.text}
        fontFamily={tokens.font.sans}
        textAnchor="middle"
        lineHeight={tokens.lineHeight.node}
      />
    </g>
  );
}

/** 流程图组件（DSL type: `flowchart`），节点坐标相对元素盒。 */
export const Flowchart: ElementComponent<"flowchart"> = ({ element, state, tokens }) => {
  const { props } = element;
  const stroke = props.stroke ?? tokens.color.blue;
  const edgeColor = props.color ?? tokens.color.muted;
  const strokeWidth = props.strokeWidth ?? tokens.stroke.medium;
  const nodeById = new Map(props.nodes.map((n) => [n.id, n]));
  const p = state.draw;

  return (
    <g>
      {p >= 1 ? (
        props.nodes.map((node) => <NodeRect key={node.id} node={node} stroke={stroke} fill={props.fill ?? tokens.color.panel} tokens={tokens} />)
      ) : (
        props.nodes.map((node, i) => {
          const shown = Math.min(1, Math.max(0, p * props.nodes.length - i));
          return shown > 0 ? (
            <g key={node.id} opacity={shown}>
              <NodeRect node={node} stroke={stroke} fill={props.fill ?? tokens.color.panel} tokens={tokens} />
            </g>
          ) : null;
        })
      )}
      {props.edges.map((edge: FlowEdge, i) => {
        const from = nodeById.get(edge.from);
        const to = nodeById.get(edge.to);
        if (!from || !to) return null;
        const fcx = from.x + from.width / 2;
        const fcy = from.y + from.height / 2;
        const tcx = to.x + to.width / 2;
        const tcy = to.y + to.height / 2;
        const [sx, sy] = rectBorderPoint(fcx, fcy, from.width, from.height, tcx, tcy);
        const [ex, ey] = rectBorderPoint(tcx, tcy, to.width, to.height, fcx, fcy);
        const angle = Math.atan2(ey - sy, ex - sx);
        const headLen = EDGE_HEAD_LENGTH;
        const shown = p >= 1 ? 1 : Math.max(0, Math.min(1, p * (props.nodes.length + props.edges.length) - props.nodes.length - i));
        const lineEndX = ex - Math.cos(angle) * headLen * 0.8;
        const lineEndY = ey - Math.sin(angle) * headLen * 0.8;
        const midX = (sx + ex) / 2;
        const midY = (sy + ey) / 2;
        return (
          <g key={`${edge.from}-${edge.to}-${i}`} opacity={shown}>
            <line x1={sx} y1={sy} x2={lineEndX} y2={lineEndY} stroke={edgeColor} strokeWidth={strokeWidth} strokeLinecap="round" />
            <polygon points={arrowHead(ex, ey, angle, headLen, headLen * 0.7)} fill={edgeColor} />
            {edge.label ? (
              <>
                {/* 边标签底衬：按字符数估算文本宽度，字号决定底衬高度。 */}
                <rect
                  x={midX - edge.label.length * 9 - tokens.space.labelXs}
                  y={midY - tokens.type.caption * 1.25}
                  width={edge.label.length * 18 + tokens.space.labelXs * 2}
                  height={tokens.type.caption * 1.5}
                  rx={tokens.radius.tile}
                  fill={props.fill ?? tokens.color.inset}
                  fillOpacity={0.9}
                />
                {/* 基线相对视觉中心上移约 1/6 字号，文字才看起来居中。 */}
                <text x={midX} y={midY - tokens.type.caption / 6} fontSize={tokens.type.caption} fill={edgeColor} fontFamily={tokens.font.sans} textAnchor="middle">
                  {edge.label}
                </text>
              </>
            ) : null}
          </g>
        );
      })}
    </g>
  );
};
