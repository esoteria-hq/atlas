// Brand v6.6 monochrome Mermaid palette, ranked layout engine, and Flowchart SVG renderer.
import type { ReactNode, RefObject } from "react";
import type { ResolvedTheme } from "../store/theme";
import type { FlowchartDiagram, FlowchartDirection } from "./mermaid-parser";

export const SVG_FONT = '"Hanken Grotesk", system-ui, -apple-system, "Segoe UI", sans-serif';

export interface MermaidPalette {
  bg: string;
  surface: string;
  surfaceAlt: string;
  ink: string;
  inkSecondary: string;
  inkMuted: string;
  stroke: string;
  strokeMuted: string;
  hairline: string;
  pieShades: readonly string[];
}

const LIGHT_PALETTE: MermaidPalette = {
  bg: "#ffffff",
  surface: "#f3f2f4",
  surfaceAlt: "#edebf0",
  ink: "#121117",
  inkSecondary: "#3f3d46",
  inkMuted: "#65626d",
  stroke: "#3f3d46",
  strokeMuted: "#8e8b97",
  hairline: "#e2e0e6",
  pieShades: ["#121117", "#3f3d46", "#65626d", "#8e8b97", "#c9c6d0", "#e2e0e6"],
};

const DARK_PALETTE: MermaidPalette = {
  bg: "#121117",
  surface: "#181720",
  surfaceAlt: "#272531",
  ink: "#edebf0",
  inkSecondary: "#c9c6d0",
  inkMuted: "#a4a1ad",
  stroke: "#c9c6d0",
  strokeMuted: "#8f8b99",
  hairline: "#272531",
  pieShades: ["#edebf0", "#c9c6d0", "#a4a1ad", "#8f8b99", "#3f3d46", "#272531"],
};

export function paletteFor(theme: ResolvedTheme): MermaidPalette {
  return theme === "dark" ? DARK_PALETTE : LIGHT_PALETTE;
}

// ---- Ranked layout for Flowchart and State diagrams ----

interface LayoutNodeBox {
  id: string;
  x: number;
  y: number;
  width: number;
  height: number;
  rank: number;
}

interface LayoutGraphResult {
  boxes: Map<string, LayoutNodeBox>;
  backEdgeIndices: Set<number>;
  width: number;
  height: number;
}

export function estimateTextWidth(text: string, charWidth = 7.4): number {
  return Math.max(24, Math.ceil(text.length * charWidth));
}

export function computeRankedLayout(
  items: ReadonlyArray<{ id: string; width: number; height: number }>,
  edges: ReadonlyArray<{ from: string; to: string }>,
  direction: FlowchartDirection,
): LayoutGraphResult {
  const ids = items.map((item) => item.id);
  const sizeById = new Map(
    items.map((item) => [item.id, { width: item.width, height: item.height }]),
  );
  const out = new Map<string, Array<{ to: string; index: number }>>();
  const parents = new Map<string, string[]>();

  edges.forEach((edge, index) => {
    const outList = out.get(edge.from) ?? [];
    outList.push({ to: edge.to, index });
    out.set(edge.from, outList);

    const parentList = parents.get(edge.to) ?? [];
    parentList.push(edge.from);
    parents.set(edge.to, parentList);
  });

  // Detect back-edges so cyclic graphs never deadlock ranking.
  const backEdgeIndices = new Set<number>();
  const visitState = new Map<string, "visiting" | "done">();
  const dfs = (id: string) => {
    visitState.set(id, "visiting");
    for (const { to, index } of out.get(id) ?? []) {
      const state = visitState.get(to);
      if (state === "visiting") backEdgeIndices.add(index);
      else if (state === undefined) dfs(to);
    }
    visitState.set(id, "done");
  };
  for (const id of ids) {
    if (!visitState.has(id)) dfs(id);
  }

  const forwardOut = new Map<string, string[]>();
  const inDegree = new Map<string, number>(ids.map((id) => [id, 0]));
  edges.forEach((edge, index) => {
    if (backEdgeIndices.has(index)) return;
    const list = forwardOut.get(edge.from) ?? [];
    list.push(edge.to);
    forwardOut.set(edge.from, list);
    inDegree.set(edge.to, (inDegree.get(edge.to) ?? 0) + 1);
  });

  const rank = new Map<string, number>(ids.map((id) => [id, 0]));
  const queue = ids.filter((id) => (inDegree.get(id) ?? 0) === 0);
  while (queue.length > 0) {
    const id = queue.shift();
    if (!id) break;
    const baseRank = rank.get(id) ?? 0;
    for (const next of forwardOut.get(id) ?? []) {
      rank.set(next, Math.max(rank.get(next) ?? 0, baseRank + 1));
      const left = (inDegree.get(next) ?? 1) - 1;
      inDegree.set(next, left);
      if (left === 0) queue.push(next);
    }
  }

  const ranks: string[][] = [];
  for (const id of ids) {
    const r = rank.get(id) ?? 0;
    const bucket = ranks[r] ?? [];
    bucket.push(id);
    ranks[r] = bucket;
  }

  const orderIndex = new Map<string, number>();
  ranks.forEach((members, rIdx) => {
    if (rIdx > 0) {
      members.sort((a, b) => {
        const avg = (id: string) => {
          const ps = (parents.get(id) ?? []).map((p) => orderIndex.get(p) ?? 0);
          return ps.length ? ps.reduce((sum, v) => sum + v, 0) / ps.length : 0;
        };
        return avg(a) - avg(b);
      });
    }
    members.forEach((id, pos) => orderIndex.set(id, pos));
  });

  const horizontal = direction === "LR" || direction === "RL";
  const padding = 24;
  const rankGap = horizontal ? 64 : 52;
  const nodeGap = horizontal ? 28 : 28;

  const rankCrossSizes = ranks.map((members) =>
    members.reduce((sum, id, idx) => {
      const sz = sizeById.get(id) ?? { width: 120, height: 42 };
      return sum + (horizontal ? sz.height : sz.width) + (idx > 0 ? nodeGap : 0);
    }, 0),
  );
  const maxCross = Math.max(120, ...rankCrossSizes);

  const rankMainSizes = ranks.map((members) =>
    Math.max(
      ...members.map((id) => {
        const sz = sizeById.get(id) ?? { width: 120, height: 42 };
        return horizontal ? sz.width : sz.height;
      }),
    ),
  );
  const totalMain =
    rankMainSizes.reduce((sum, v) => sum + v, 0) + Math.max(0, ranks.length - 1) * rankGap;

  const totalWidth = (horizontal ? totalMain : maxCross) + padding * 2;
  const totalHeight = (horizontal ? maxCross : totalMain) + padding * 2;

  const boxes = new Map<string, LayoutNodeBox>();
  let mainOffset = padding;

  ranks.forEach((members, rIdx) => {
    const mainSize = rankMainSizes[rIdx] ?? 42;
    const crossTotal = rankCrossSizes[rIdx] ?? 0;
    let crossOffset = padding + (maxCross - crossTotal) / 2;

    for (const id of members) {
      const sz = sizeById.get(id) ?? { width: 120, height: 42 };
      const rawX = horizontal ? mainOffset + mainSize / 2 : crossOffset + sz.width / 2;
      const x = direction === "RL" ? totalWidth - rawX : rawX;
      const y = horizontal ? crossOffset + sz.height / 2 : mainOffset + mainSize / 2;
      boxes.set(id, { id, x, y, width: sz.width, height: sz.height, rank: rIdx });
      crossOffset += (horizontal ? sz.height : sz.width) + nodeGap;
    }
    mainOffset += mainSize + rankGap;
  });

  return { boxes, backEdgeIndices, width: totalWidth, height: totalHeight };
}

// ---- SVG Renderers ----

export function FlowchartSvg({
  diagram,
  palette,
  markerId,
  svgRef,
}: {
  diagram: FlowchartDiagram;
  palette: MermaidPalette;
  markerId: string;
  svgRef: RefObject<SVGSVGElement | null>;
}) {
  const sizedNodes = diagram.nodes.map((node) => {
    const textW = estimateTextWidth(node.label);
    if (node.shape === "circle") {
      const diameter = Math.max(52, Math.min(110, textW + 24));
      return { id: node.id, width: diameter, height: diameter };
    }
    if (node.shape === "diamond") {
      const w = Math.max(108, Math.min(220, textW + 46));
      const h = Math.max(54, Math.min(92, Math.round(w * 0.52)));
      return { id: node.id, width: w, height: h };
    }
    return {
      id: node.id,
      width: Math.max(96, Math.min(240, textW + 32)),
      height: 42,
    };
  });

  const layout = computeRankedLayout(sizedNodes, diagram.edges, diagram.direction);
  const horizontal = diagram.direction === "LR" || diagram.direction === "RL";
  const reverseHorizontal = diagram.direction === "RL";

  return (
    <svg
      ref={svgRef}
      role="img"
      aria-label={`Mermaid flowchart diagram (${diagram.nodes.length} nodes)`}
      viewBox={`0 0 ${layout.width} ${layout.height}`}
      width={layout.width}
      height={layout.height}
      style={{ display: "block", maxWidth: "100%", height: "auto", margin: "0 auto" }}
    >
      <defs>
        <marker
          id={markerId}
          viewBox="0 0 10 10"
          refX="9"
          refY="5"
          markerWidth="7"
          markerHeight="7"
          orient="auto"
        >
          <path d="M0,1 L9,5 L0,9 z" fill={palette.stroke} />
        </marker>
      </defs>

      {diagram.edges.map((edge, idx) => {
        const from = layout.boxes.get(edge.from);
        const to = layout.boxes.get(edge.to);
        if (!from || !to) return null;
        const isBack = layout.backEdgeIndices.has(idx);

        let sx = from.x;
        let sy = from.y + from.height / 2;
        let tx = to.x;
        let ty = to.y - to.height / 2;

        if (horizontal) {
          const sign = reverseHorizontal ? -1 : 1;
          sx = from.x + sign * (from.width / 2);
          sy = from.y;
          tx = to.x - sign * (to.width / 2);
          ty = to.y;
        }

        let pathD: string;
        let labelX: number;
        let labelY: number;

        if (edge.from === edge.to) {
          const r = Math.max(from.width, from.height) / 2 + 18;
          pathD = `M${from.x + from.width / 2},${from.y - 6} C${from.x + r + 18},${from.y - 26} ${from.x + r + 18},${from.y + 26} ${from.x + from.width / 2},${from.y + 6}`;
          labelX = from.x + r + 14;
          labelY = from.y;
        } else if (isBack) {
          if (horizontal) {
            const arcY = Math.min(from.y, to.y) - Math.max(from.height, to.height) / 2 - 22;
            pathD = `M${from.x},${from.y - from.height / 2} C${from.x},${arcY} ${to.x},${arcY} ${to.x},${to.y - to.height / 2}`;
            labelX = (from.x + to.x) / 2;
            labelY = arcY + 4;
          } else {
            const arcX = Math.max(from.x + from.width / 2, to.x + to.width / 2) + 26;
            pathD = `M${from.x + from.width / 2},${from.y} C${arcX},${from.y} ${arcX},${to.y} ${to.x + to.width / 2},${to.y}`;
            labelX = arcX;
            labelY = (from.y + to.y) / 2;
          }
        } else if (horizontal) {
          const mx = (sx + tx) / 2;
          pathD = `M${sx},${sy} C${mx},${sy} ${mx},${ty} ${tx},${ty}`;
          labelX = mx;
          labelY = (sy + ty) / 2;
        } else {
          const my = (sy + ty) / 2;
          pathD = `M${sx},${sy} C${sx},${my} ${tx},${my} ${tx},${ty}`;
          labelX = (sx + tx) / 2;
          labelY = my;
        }

        const strokeWidth = edge.style === "thick" ? 2.4 : 1.4;
        const dashArray = edge.style === "dashed" || isBack ? "5 4" : undefined;
        const pillWidth = edge.label ? estimateTextWidth(edge.label, 6.4) + 12 : 0;

        return (
          <g key={`${edge.from}-${edge.to}-${idx}`}>
            <path
              d={pathD}
              fill="none"
              stroke={palette.stroke}
              strokeWidth={strokeWidth}
              strokeDasharray={dashArray}
              markerEnd={edge.directed ? `url(#${markerId})` : undefined}
            />
            {edge.label ? (
              <g>
                <rect
                  x={labelX - pillWidth / 2}
                  y={labelY - 10}
                  width={pillWidth}
                  height={20}
                  rx={6}
                  fill={palette.bg}
                  stroke={palette.hairline}
                  strokeWidth={1}
                />
                <text
                  x={labelX}
                  y={labelY + 4}
                  textAnchor="middle"
                  fill={palette.inkMuted}
                  fontSize={11}
                  fontFamily={SVG_FONT}
                >
                  {edge.label}
                </text>
              </g>
            ) : null}
          </g>
        );
      })}

      {diagram.nodes.map((node) => {
        const box = layout.boxes.get(node.id);
        if (!box) return null;
        const left = box.x - box.width / 2;
        const top = box.y - box.height / 2;

        let shapeEl: ReactNode;
        if (node.shape === "diamond") {
          const pts = `${box.x},${top} ${left + box.width},${box.y} ${box.x},${top + box.height} ${left},${box.y}`;
          shapeEl = (
            <polygon
              points={pts}
              fill={palette.surface}
              stroke={palette.stroke}
              strokeWidth={1.4}
            />
          );
        } else if (node.shape === "circle") {
          shapeEl = (
            <circle
              cx={box.x}
              cy={box.y}
              r={box.width / 2}
              fill={palette.surface}
              stroke={palette.stroke}
              strokeWidth={1.4}
            />
          );
        } else {
          shapeEl = (
            <rect
              x={left}
              y={top}
              width={box.width}
              height={box.height}
              rx={node.shape === "round" ? box.height / 2 : 8}
              fill={palette.surface}
              stroke={palette.stroke}
              strokeWidth={1.4}
            />
          );
        }

        return (
          <g key={node.id}>
            {shapeEl}
            <text
              x={box.x}
              y={box.y + 4}
              textAnchor="middle"
              fill={palette.ink}
              fontSize={12.5}
              fontWeight={500}
              fontFamily={SVG_FONT}
            >
              {node.label}
            </text>
          </g>
        );
      })}
    </svg>
  );
}
