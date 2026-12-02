// Diagrams: a flow of boxes and arrows laid out in ranks, a two-by-two matrix and a Venn diagram,
// and the layout itself for a diagram a Canvas draws on its own.
import type { ReactNode } from "react";
import { placed } from "./place";
import { seriesColour, useCanvasTheme } from "./theme";

export interface DAGLayoutOptions {
  nodes: Array<{ id: string }>;
  edges: Array<{ from: string; to: string }>;
  direction?: "vertical" | "horizontal";
  nodeWidth?: number;
  nodeHeight?: number;
  rankGap?: number;
  nodeGap?: number;
  padding?: number;
}

export interface DAGLayoutNode {
  id: string;
  x: number;
  y: number;
  rank: number;
  order: number;
}

export interface DAGLayoutEdge {
  from: string;
  to: string;
  sourceX: number;
  sourceY: number;
  targetX: number;
  targetY: number;
  isBackEdge: boolean;
}

export interface DAGLayoutRank {
  rank: number;
  x: number;
  y: number;
  width: number;
  height: number;
  nodeIds: string[];
}

export interface DAGLayoutResult {
  nodes: DAGLayoutNode[];
  edges: DAGLayoutEdge[];
  ranks: DAGLayoutRank[];
  direction: "vertical" | "horizontal";
  width: number;
  height: number;
}

/** Each node's edges out (with their index), and each node's parents, in the order given. */
function edgesOf(edges: Array<{ from: string; to: string }>): {
  out: Map<string, Array<{ to: string; index: number }>>;
  parents: Map<string, string[]>;
} {
  const out = new Map<string, Array<{ to: string; index: number }>>();
  const parents = new Map<string, string[]>();
  edges.forEach(({ from, to }, index) => {
    listOf(out, from).push({ to, index });
    listOf(parents, to).push(from);
  });
  return { out, parents };
}

function listOf<T>(lists: Map<string, T[]>, key: string): T[] {
  const list = lists.get(key) ?? [];
  if (!lists.has(key)) lists.set(key, list);
  return list;
}

/** The edges (by index) that close a loop, found walking depth first from each node in turn. */
function backEdges(ids: string[], edges: Array<{ from: string; to: string }>): Set<number> {
  const back = new Set<number>();
  const state = new Map<string, "open" | "done">();
  const { out } = edgesOf(edges);
  const visit = (id: string): void => {
    state.set(id, "open");
    for (const { to, index } of out.get(id) ?? []) {
      const seen = state.get(to);
      if (seen === "open") back.add(index);
      else if (seen === undefined) visit(to);
    }
    state.set(id, "done");
  };
  ids.forEach((id) => state.has(id) || visit(id));
  return back;
}

/** The nodes in ranks by longest path from the sources over `forward` edges (which close no
 * loop), each rank ordered by its parents' average place in the rank before. */
function rankedNodes(ids: string[], forward: Array<{ from: string; to: string }>): string[][] {
  const { out, parents } = edgesOf(forward);
  const rank = new Map(ids.map((id) => [id, 0]));
  // Each node ranked once all its parents are: the longest path, in one pass over the edges.
  const waiting = new Map(ids.map((id) => [id, parents.get(id)?.length ?? 0]));
  const ready = ids.filter((id) => waiting.get(id) === 0);
  for (let id = ready.pop(); id !== undefined; id = ready.pop()) {
    for (const { to } of out.get(id) ?? []) {
      rank.set(to, Math.max(rank.get(to) ?? 0, (rank.get(id) ?? 0) + 1));
      const left = (waiting.get(to) ?? 1) - 1;
      waiting.set(to, left);
      if (left === 0) ready.push(to);
    }
  }
  const ranks: string[][] = [];
  ids.forEach((id) => (ranks[rank.get(id) ?? 0] ??= []).push(id));
  const order = new Map<string, number>();
  const place = (id: string): number => {
    const above = (parents.get(id) ?? []).map((parent) => order.get(parent) ?? 0);
    return above.length ? above.reduce((a, b) => a + b, 0) / above.length : 0;
  };
  return Array.from(ranks, (members = [], index) => {
    if (index > 0) {
      const places = new Map(members.map((id) => [id, place(id)]));
      members.sort((a, b) => (places.get(a) ?? 0) - (places.get(b) ?? 0));
    }
    members.forEach((id, at) => order.set(id, at));
    return members;
  });
}

/** Ranks by longest path from the sources (edges that close a loop are back edges and don't
 * rank), each rank ordered by its parents' average place; `x`, `y` are node centres. */
export function computeDAGLayout(options: DAGLayoutOptions): DAGLayoutResult {
  const direction = options.direction ?? "vertical";
  const width = options.nodeWidth ?? 140;
  const height = options.nodeHeight ?? 44;
  const rankGap = options.rankGap ?? 48;
  const nodeGap = options.nodeGap ?? 24;
  const padding = options.padding ?? 8;
  const vertical = direction === "vertical";
  const ids = options.nodes.map((node) => node.id);
  const known = new Set(ids);
  const edges = options.edges.filter((edge) => known.has(edge.from) && known.has(edge.to));
  const back = backEdges(ids, edges);
  const ranks = rankedNodes(
    ids,
    edges.filter((_, index) => !back.has(index)),
  );
  const widest = ranks.reduce((most, members) => Math.max(most, members.length), 1);
  const across = (count: number): number =>
    count * (vertical ? width : height) + (count - 1) * nodeGap;
  const span = across(widest);
  const nodes: DAGLayoutNode[] = [];
  const rankBoxes: DAGLayoutRank[] = [];
  ranks.forEach((members, index) => {
    const offset = (span - across(members.length)) / 2;
    const along = padding + index * ((vertical ? height : width) + rankGap);
    members.forEach((id, at) => {
      const side = padding + offset + at * ((vertical ? width : height) + nodeGap);
      const [x, y] = vertical
        ? [side + width / 2, along + height / 2]
        : [along + width / 2, side + height / 2];
      nodes.push({ id, x, y, rank: index, order: at });
    });
    rankBoxes.push(
      vertical
        ? { rank: index, x: padding, y: along, width: span, height, nodeIds: members }
        : { rank: index, x: along, y: padding, width, height: span, nodeIds: members },
    );
  });
  const at = new Map(nodes.map((node) => [node.id, node]));
  const laid: DAGLayoutEdge[] = edges.map((edge, index) => {
    const from = at.get(edge.from);
    const to = at.get(edge.to);
    const [sx, sy, tx, ty] = vertical
      ? [from?.x ?? 0, (from?.y ?? 0) + height / 2, to?.x ?? 0, (to?.y ?? 0) - height / 2]
      : [(from?.x ?? 0) + width / 2, from?.y ?? 0, (to?.x ?? 0) - width / 2, to?.y ?? 0];
    return {
      from: edge.from,
      to: edge.to,
      sourceX: sx,
      sourceY: sy,
      targetX: tx,
      targetY: ty,
      isBackEdge: back.has(index),
    };
  });
  const length =
    padding * 2 +
    ranks.length * (vertical ? height : width) +
    Math.max(0, ranks.length - 1) * rankGap;
  return {
    nodes,
    edges: laid,
    ranks: rankBoxes,
    direction,
    width: vertical ? span + padding * 2 : length,
    height: vertical ? length : span + padding * 2,
  };
}

export type DiagramNodeKind = "box" | "decision" | "terminal" | "person";

export interface DiagramNode {
  id: string;
  label: string;
  detail?: string;
  kind?: DiagramNodeKind;
  avatar?: string;
  series?: number;
}

export interface DiagramEdge {
  from: string;
  to: string;
  label?: string;
  detail?: string;
  dashed?: boolean;
}

const NODE_WIDTH = 150;
const NODE_HEIGHT = 48;

export function Diagram(props: {
  nodes: DiagramNode[];
  edges: DiagramEdge[];
  direction?: "horizontal" | "vertical";
}): ReactNode {
  const theme = useCanvasTheme();
  const layout = computeDAGLayout({
    nodes: props.nodes,
    edges: props.edges,
    direction: props.direction ?? "vertical",
    nodeWidth: NODE_WIDTH,
    nodeHeight: NODE_HEIGHT,
  });
  const where = new Map(layout.nodes.map((node) => [node.id, node]));
  return (
    <svg
      className="ac-chart"
      viewBox={`0 0 ${layout.width} ${layout.height}`}
      style={{ maxWidth: layout.width }}
      role="img"
      aria-label="Diagram"
      {...placed(props)}
    >
      <defs>
        <marker
          id="ac-arrow"
          viewBox="0 0 10 10"
          refX="9"
          refY="5"
          markerWidth="7"
          markerHeight="7"
          orient="auto"
        >
          <path d="M0,0 L10,5 L0,10 z" fill={theme.border.strong} />
        </marker>
      </defs>
      {layout.edges.map((edge, index) => (
        <DiagramArrow
          key={index}
          edge={edge}
          given={props.edges.find((each) => each.from === edge.from && each.to === edge.to)}
          vertical={layout.direction === "vertical"}
        />
      ))}
      {props.nodes.map((node) => {
        const at = where.get(node.id);
        return at ? <DiagramBox key={node.id} node={node} x={at.x} y={at.y} /> : null;
      })}
    </svg>
  );
}

/** An edge's arrow: a curve down the ranks or a line across them, dashed when asked or when it
 * closes a loop, with its label beside it. */
function DiagramArrow(props: {
  edge: DAGLayoutEdge;
  given: DiagramEdge | undefined;
  vertical: boolean;
}): ReactNode {
  const theme = useCanvasTheme();
  const { edge, given } = props;
  const middle = (edge.sourceY + edge.targetY) / 2;
  const d = props.vertical
    ? `M${edge.sourceX},${edge.sourceY} C${edge.sourceX},${middle} ${edge.targetX},${middle} ${edge.targetX},${edge.targetY}`
    : `M${edge.sourceX},${edge.sourceY} L${edge.targetX},${edge.targetY}`;
  return (
    <g>
      <path
        className="ac-edge"
        d={d}
        strokeDasharray={given?.dashed || edge.isBackEdge ? "4 3" : undefined}
        markerEnd="url(#ac-arrow)"
      />
      {given?.label && (
        <text
          x={(edge.sourceX + edge.targetX) / 2 + 6}
          y={middle}
          style={{ fill: theme.text.tertiary, fontSize: 11 }}
        >
          {given.label}
        </text>
      )}
    </g>
  );
}

/** A node centred on `x`, `y`: a diamond for a decision, a pill for a terminal, else a box, edged
 * in its series' colour when it has one. */
function DiagramBox({
  node,
  x: middle,
  y: centre,
}: {
  node: DiagramNode;
  x: number;
  y: number;
}): ReactNode {
  const theme = useCanvasTheme();
  const [x, y] = [middle - NODE_WIDTH / 2, centre - NODE_HEIGHT / 2];
  const stroke = node.series !== undefined ? seriesColour(theme, node.series) : undefined;
  const shape =
    node.kind === "decision" ? (
      <polygon
        points={`${middle},${y} ${x + NODE_WIDTH},${centre} ${middle},${y + NODE_HEIGHT} ${x},${centre}`}
        style={{ stroke }}
      />
    ) : (
      <rect
        x={x}
        y={y}
        width={NODE_WIDTH}
        height={NODE_HEIGHT}
        rx={node.kind === "terminal" ? NODE_HEIGHT / 2 : 8}
        style={{ stroke }}
      />
    );
  return (
    <g className="ac-node" data-canvas-row={node.id}>
      {shape}
      <text x={middle} y={node.detail ? centre - 2 : centre + 4} textAnchor="middle">
        {node.label}
      </text>
      {node.detail && (
        <text className="ac-node-detail" x={middle} y={centre + 14} textAnchor="middle">
          {node.detail}
        </text>
      )}
    </g>
  );
}

export interface MatrixAxes {
  x: [string, string];
  y?: [string, string];
}

export interface MatrixPoint {
  label: string;
  /** 0 to 1 along each axis. */
  x: number;
  y: number;
}

export function Matrix2x2(props: {
  axes: MatrixAxes;
  quadrants?: [string, string, string, string];
  points: MatrixPoint[];
}): ReactNode {
  const theme = useCanvasTheme();
  const size = 360;
  const pad = 28;
  const inner = size - pad * 2;
  const quadrants = props.quadrants ?? ["", "", "", ""];
  return (
    <svg
      className="ac-chart"
      viewBox={`0 0 ${size} ${size}`}
      style={{ maxWidth: size }}
      role="img"
      aria-label="Two by two matrix"
      {...placed(props)}
    >
      <rect x={pad} y={pad} width={inner} height={inner} fill="none" className="ac-axis" />
      <line
        className="ac-axis"
        x1={pad + inner / 2}
        x2={pad + inner / 2}
        y1={pad}
        y2={pad + inner}
      />
      <line
        className="ac-axis"
        x1={pad}
        x2={pad + inner}
        y1={pad + inner / 2}
        y2={pad + inner / 2}
      />
      {[
        [pad + 8, pad + 16],
        [pad + inner / 2 + 8, pad + 16],
        [pad + 8, pad + inner / 2 + 16],
        [pad + inner / 2 + 8, pad + inner / 2 + 16],
      ].map(([x, y], index) => (
        <text key={index} x={x} y={y}>
          {quadrants[index]}
        </text>
      ))}
      <text x={pad} y={size - 8}>
        {props.axes.x[0]}
      </text>
      <text x={size - pad} y={size - 8} textAnchor="end">
        {props.axes.x[1]}
      </text>
      {props.axes.y && (
        <>
          <text x={12} y={size - pad} transform={`rotate(-90 12 ${size - pad})`}>
            {props.axes.y[0]}
          </text>
          <text x={12} y={pad} transform={`rotate(-90 12 ${pad})`} textAnchor="end">
            {props.axes.y[1]}
          </text>
        </>
      )}
      {props.points.map((point, index) => {
        const cx = pad + Math.min(1, Math.max(0, point.x)) * inner;
        const cy = pad + inner - Math.min(1, Math.max(0, point.y)) * inner;
        return (
          <g key={index}>
            <circle cx={cx} cy={cy} r={5} fill={theme.dataviz.categorical[0]} />
            <text className="ac-value" x={cx + 8} y={cy + 4}>
              {point.label}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

export interface VennSet {
  label: string;
  count?: number | string;
  items?: string[];
}

/** Two or three sets and what they share. */
export function Venn(props: { sets: VennSet[]; overlap?: number | string }): ReactNode {
  const theme = useCanvasTheme();
  const sets = props.sets.slice(0, 3);
  const centres =
    sets.length === 3
      ? [
          [150, 110],
          [230, 110],
          [190, 180],
        ]
      : [
          [150, 130],
          [250, 130],
        ];
  return (
    <svg
      className="ac-chart ac-venn"
      viewBox="0 0 400 280"
      style={{ maxWidth: 400 }}
      role="img"
      aria-label="Venn diagram"
      {...placed(props)}
    >
      {sets.map((set, index) => {
        const [cx = 0, cy = 0] = centres[index] ?? [];
        return (
          <g key={set.label}>
            <circle
              cx={cx}
              cy={cy}
              r={90}
              fill={seriesColour(theme, index)}
              fillOpacity={0.14}
              stroke={seriesColour(theme, index)}
            />
            <text
              x={cx + (cx < 200 ? -40 : cx > 200 ? 40 : 0)}
              y={cy + (index === 2 ? 50 : -20)}
              textAnchor="middle"
            >
              {set.label}
            </text>
            {set.count !== undefined && (
              <text
                className="ac-value"
                x={cx + (cx < 200 ? -40 : cx > 200 ? 40 : 0)}
                y={cy + (index === 2 ? 66 : -4)}
                textAnchor="middle"
              >
                {set.count}
              </text>
            )}
          </g>
        );
      })}
      {props.overlap !== undefined && (
        <text
          className="ac-value"
          x={sets.length === 3 ? 190 : 200}
          y={sets.length === 3 ? 140 : 134}
          textAnchor="middle"
        >
          {props.overlap}
        </text>
      )}
    </svg>
  );
}
