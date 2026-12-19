import type { ElementComponent } from "../registry";
import { SANS_FONT, MultilineText, arrowHead, rectBorderPoint } from "../draw";
import { TYPE } from "../theme";
import type { ElementOf } from "@videomaker/scene-dsl";

type FlowNode = ElementOf<"flowchart">["props"]["nodes"][number];
type FlowEdge = ElementOf<"flowchart">["props"]["edges"][number];

const NODE_FONT_MAX = 34;
const NODE_FONT_MIN = 14;

function NodeRect({ node, stroke, fill }: { node: FlowNode; stroke: string; fill: string }) {
  const fontSize = Math.max(
    NODE_FONT_MIN,
    Math.min(NODE_FONT_MAX, Math.min(node.width / (Math.max(node.label.length, 1) * 1.05), node.height * 0.45)),
  );
  return (
    <g>
      <rect
        x={node.x}
        y={node.y}
        width={node.width}
        height={node.height}
        rx={Math.min(12, node.height * 0.2)}
        fill={fill}
        stroke={stroke}
        strokeWidth={3}
      />
      <MultilineText
        x={node.x + node.width / 2}
        y={node.y + node.height / 2 + fontSize * 0.35}
        text={node.label}
        fontSize={fontSize}
        maxWidth={node.width * 0.86}
        fill="#F9FAFB"
        fontFamily={SANS_FONT}
        textAnchor="middle"
        lineHeight={1.2}
      />
    </g>
  );
}

/** 流程图组件（DSL type: `flowchart`），节点坐标相对元素盒。 */
export const Flowchart: ElementComponent<"flowchart"> = ({ element, state }) => {
  const { props } = element;
  const stroke = props.stroke ?? "#60A5FA";
  const edgeColor = props.color ?? "#94A3B8";
  const strokeWidth = props.strokeWidth ?? 3;
  const nodeById = new Map(props.nodes.map((n) => [n.id, n]));
  const p = state.draw;

  return (
    <g>
      {p >= 1 ? (
        props.nodes.map((node) => <NodeRect key={node.id} node={node} stroke={stroke} fill={props.fill ?? "#1F2937"} />)
      ) : (
        props.nodes.map((node, i) => {
          const shown = Math.min(1, Math.max(0, p * props.nodes.length - i));
          return shown > 0 ? (
            <g key={node.id} opacity={shown}>
              <NodeRect node={node} stroke={stroke} fill={props.fill ?? "#1F2937"} />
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
        const headLen = 16;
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
                <rect
                  x={midX - edge.label.length * 9 - 10}
                  y={midY - 30}
                  width={edge.label.length * 18 + 20}
                  height={36}
                  rx={8}
                  fill={props.fill ?? "#111827"}
                  fillOpacity={0.9}
                />
                <text x={midX} y={midY - 4} fontSize={TYPE.caption} fill={edgeColor} fontFamily={SANS_FONT} textAnchor="middle">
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
