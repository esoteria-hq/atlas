// Brand v6.6 monochrome Mermaid SVG renderers for sequence, state, and pie diagrams.
import type { RefObject } from "react";
import {
  computeRankedLayout,
  estimateTextWidth,
  type MermaidPalette,
  SVG_FONT,
} from "./mermaid-flow-svg";
import type { PieDiagram, PieSlice, SequenceDiagram, StateDiagram } from "./mermaid-parser";

export function SequenceSvg({
  diagram,
  palette,
  markerId,
  openMarkerId,
  svgRef,
}: {
  diagram: SequenceDiagram;
  palette: MermaidPalette;
  markerId: string;
  openMarkerId: string;
  svgRef: RefObject<SVGSVGElement | null>;
}) {
  const paddingX = 28;
  const paddingY = 22;
  const boxHeight = 36;
  const rowGap = 44;

  const colWidths = diagram.participants.map((p) => Math.max(108, estimateTextWidth(p.label) + 28));
  const minGap = 40;
  const xById = new Map<string, number>();
  const widthById = new Map<string, number>();

  let cursorX = paddingX;
  diagram.participants.forEach((p, idx) => {
    const w = colWidths[idx] ?? 108;
    const cx = cursorX + w / 2;
    xById.set(p.id, cx);
    widthById.set(p.id, w);
    cursorX += w + minGap;
  });

  const totalWidth = Math.max(280, cursorX - minGap + paddingX);
  const lifelineTop = paddingY + boxHeight;
  const messagesHeight = Math.max(1, diagram.messages.length) * rowGap + 24;
  const lifelineBottom = lifelineTop + messagesHeight;
  const totalHeight = lifelineBottom + boxHeight + paddingY;

  return (
    <svg
      ref={svgRef}
      role="img"
      aria-label={`Mermaid sequence diagram (${diagram.participants.length} participants)`}
      viewBox={`0 0 ${totalWidth} ${totalHeight}`}
      width={totalWidth}
      height={totalHeight}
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
        <marker
          id={openMarkerId}
          viewBox="0 0 10 10"
          refX="9"
          refY="5"
          markerWidth="7"
          markerHeight="7"
          orient="auto"
        >
          <path
            d="M1,1 L9,5 L1,9"
            fill="none"
            stroke={palette.stroke}
            strokeWidth="1.6"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </marker>
      </defs>

      {diagram.participants.map((p) => {
        const cx = xById.get(p.id) ?? 0;
        const w = widthById.get(p.id) ?? 108;
        return (
          <g key={p.id}>
            <line
              x1={cx}
              y1={lifelineTop}
              x2={cx}
              y2={lifelineBottom}
              stroke={palette.strokeMuted}
              strokeWidth={1.2}
              strokeDasharray="4 4"
            />
            <rect
              x={cx - w / 2}
              y={paddingY}
              width={w}
              height={boxHeight}
              rx={8}
              fill={palette.surface}
              stroke={palette.stroke}
              strokeWidth={1.4}
            />
            <text
              x={cx}
              y={paddingY + boxHeight / 2 + 4}
              textAnchor="middle"
              fill={palette.ink}
              fontSize={12.5}
              fontWeight={500}
              fontFamily={SVG_FONT}
            >
              {p.label}
            </text>
            <rect
              x={cx - w / 2}
              y={lifelineBottom}
              width={w}
              height={boxHeight}
              rx={8}
              fill={palette.surface}
              stroke={palette.stroke}
              strokeWidth={1.4}
            />
            <text
              x={cx}
              y={lifelineBottom + boxHeight / 2 + 4}
              textAnchor="middle"
              fill={palette.ink}
              fontSize={12.5}
              fontWeight={500}
              fontFamily={SVG_FONT}
            >
              {p.label}
            </text>
          </g>
        );
      })}

      {diagram.messages.map((msg, idx) => {
        const x1 = xById.get(msg.from) ?? 0;
        const x2 = xById.get(msg.to) ?? 0;
        const y = lifelineTop + 28 + idx * rowGap;
        const endMarker = msg.arrow === "filled" ? `url(#${markerId})` : `url(#${openMarkerId})`;

        if (msg.from === msg.to) {
          const loopW = 34;
          const loopH = 22;
          return (
            <g key={`${msg.from}-${idx}`}>
              <path
                d={`M${x1},${y} H${x1 + loopW} V${y + loopH} H${x1 + 2}`}
                fill="none"
                stroke={palette.stroke}
                strokeWidth={1.4}
                strokeDasharray={msg.dashed ? "5 4" : undefined}
                markerEnd={endMarker}
              />
              <text
                x={x1 + loopW + 8}
                y={y + loopH / 2 + 4}
                textAnchor="start"
                fill={palette.inkSecondary}
                fontSize={11.5}
                fontFamily={SVG_FONT}
              >
                {msg.text}
              </text>
            </g>
          );
        }

        const midX = (x1 + x2) / 2;
        return (
          <g key={`${msg.from}-${msg.to}-${idx}`}>
            <line
              x1={x1}
              y1={y}
              x2={x2}
              y2={y}
              stroke={palette.stroke}
              strokeWidth={1.4}
              strokeDasharray={msg.dashed ? "5 4" : undefined}
              markerEnd={endMarker}
            />
            <text
              x={midX}
              y={y - 7}
              textAnchor="middle"
              fill={palette.inkSecondary}
              fontSize={11.5}
              fontFamily={SVG_FONT}
            >
              {msg.text}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

export function StateSvg({
  diagram,
  palette,
  markerId,
  svgRef,
}: {
  diagram: StateDiagram;
  palette: MermaidPalette;
  markerId: string;
  svgRef: RefObject<SVGSVGElement | null>;
}) {
  const sizedStates = diagram.states.map((state) => {
    if (state.special !== "none") return { id: state.id, width: 26, height: 26 };
    return {
      id: state.id,
      width: Math.max(96, Math.min(240, estimateTextWidth(state.label) + 32)),
      height: 40,
    };
  });

  const layout = computeRankedLayout(sizedStates, diagram.transitions, "TD");

  return (
    <svg
      ref={svgRef}
      role="img"
      aria-label={`Mermaid state diagram (${diagram.states.length} states)`}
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

      {diagram.transitions.map((tr, idx) => {
        const from = layout.boxes.get(tr.from);
        const to = layout.boxes.get(tr.to);
        if (!from || !to) return null;
        const isBack = layout.backEdgeIndices.has(idx);

        const sx = from.x;
        const sy = from.y + from.height / 2;
        const tx = to.x;
        const ty = to.y - to.height / 2;
        const my = (sy + ty) / 2;

        const pathD = isBack
          ? (() => {
              const arcX = Math.max(from.x + from.width / 2, to.x + to.width / 2) + 26;
              return `M${from.x + from.width / 2},${from.y} C${arcX},${from.y} ${arcX},${to.y} ${to.x + to.width / 2},${to.y}`;
            })()
          : `M${sx},${sy} C${sx},${my} ${tx},${my} ${tx},${ty}`;
        const labelX = isBack
          ? Math.max(from.x + from.width / 2, to.x + to.width / 2) + 26
          : (sx + tx) / 2;
        const labelY = isBack ? (from.y + to.y) / 2 : my;
        const pillWidth = tr.label ? estimateTextWidth(tr.label, 6.4) + 12 : 0;

        return (
          <g key={`${tr.from}-${tr.to}-${idx}`}>
            <path
              d={pathD}
              fill="none"
              stroke={palette.stroke}
              strokeWidth={1.4}
              strokeDasharray={isBack ? "5 4" : undefined}
              markerEnd={`url(#${markerId})`}
            />
            {tr.label ? (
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
                  {tr.label}
                </text>
              </g>
            ) : null}
          </g>
        );
      })}

      {diagram.states.map((state) => {
        const box = layout.boxes.get(state.id);
        if (!box) return null;
        if (state.special === "start") {
          return <circle key={state.id} cx={box.x} cy={box.y} r={9} fill={palette.ink} />;
        }
        if (state.special === "end") {
          return (
            <g key={state.id}>
              <circle
                cx={box.x}
                cy={box.y}
                r={11}
                fill={palette.bg}
                stroke={palette.ink}
                strokeWidth={1.6}
              />
              <circle cx={box.x} cy={box.y} r={6} fill={palette.ink} />
            </g>
          );
        }
        return (
          <g key={state.id}>
            <rect
              x={box.x - box.width / 2}
              y={box.y - box.height / 2}
              width={box.width}
              height={box.height}
              rx={12}
              fill={palette.surface}
              stroke={palette.stroke}
              strokeWidth={1.4}
            />
            <text
              x={box.x}
              y={box.y + 4}
              textAnchor="middle"
              fill={palette.ink}
              fontSize={12.5}
              fontWeight={500}
              fontFamily={SVG_FONT}
            >
              {state.label}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

interface PieSegment {
  slice: PieSlice;
  fill: string;
  pct: number;
  pathD: string | null;
}

function buildPieSegments(
  slices: readonly PieSlice[],
  cx: number,
  cy: number,
  radius: number,
  palette: MermaidPalette,
): PieSegment[] {
  const total = slices.reduce((sum, slice) => sum + slice.value, 0);
  let startAngle = -Math.PI / 2;
  const out: PieSegment[] = [];
  for (let idx = 0; idx < slices.length; idx += 1) {
    const slice = slices[idx];
    if (!slice) continue;
    const ratio = total > 0 ? slice.value / total : 0;
    const sweep = ratio * Math.PI * 2;
    const endAngle = startAngle + sweep;
    const x1 = cx + radius * Math.cos(startAngle);
    const y1 = cy + radius * Math.sin(startAngle);
    const x2 = cx + radius * Math.cos(endAngle);
    const y2 = cy + radius * Math.sin(endAngle);
    const largeArc = sweep > Math.PI ? 1 : 0;
    const fill = palette.pieShades[idx % palette.pieShades.length] ?? palette.ink;
    const pct = Math.round(ratio * 100);
    const pathD =
      slices.length === 1
        ? null
        : `M${cx},${cy} L${x1.toFixed(2)},${y1.toFixed(2)} A${radius},${radius} 0 ${largeArc} 1 ${x2.toFixed(2)},${y2.toFixed(2)} Z`;
    startAngle = endAngle;
    out.push({ slice, fill, pct, pathD });
  }
  return out;
}

export function PieSvg({
  diagram,
  palette,
  svgRef,
}: {
  diagram: PieDiagram;
  palette: MermaidPalette;
  svgRef: RefObject<SVGSVGElement | null>;
}) {
  const titleOffset = diagram.title ? 32 : 0;
  const radius = 84;
  const cx = 114;
  const cy = 24 + titleOffset + radius;
  const legendX = 232;
  const legendTop = 28 + titleOffset;
  const legendRowHeight = 24;
  const maxLabelW = Math.max(
    110,
    ...diagram.slices.map((s) => estimateTextWidth(`${s.label} (100%)`, 6.8)),
  );
  const width = Math.max(380, legendX + 24 + maxLabelW + 20);
  const height = Math.max(
    cy + radius + 24,
    legendTop + diagram.slices.length * legendRowHeight + 20,
  );
  const segments = buildPieSegments(diagram.slices, cx, cy, radius, palette);

  return (
    <svg
      ref={svgRef}
      role="img"
      aria-label={diagram.title ? `Mermaid pie chart: ${diagram.title}` : "Mermaid pie chart"}
      viewBox={`0 0 ${width} ${height}`}
      width={width}
      height={height}
      style={{ display: "block", maxWidth: "100%", height: "auto", margin: "0 auto" }}
    >
      {diagram.title ? (
        <text
          x={width / 2}
          y={24}
          textAnchor="middle"
          fill={palette.ink}
          fontSize={13.5}
          fontWeight={600}
          fontFamily={SVG_FONT}
        >
          {diagram.title}
        </text>
      ) : null}

      {segments.map(({ slice, fill, pathD }, idx) =>
        pathD ? (
          <path
            key={`${slice.label}-${idx}`}
            d={pathD}
            fill={fill}
            stroke={palette.bg}
            strokeWidth={1.6}
          />
        ) : (
          <circle
            key={`${slice.label}-${idx}`}
            cx={cx}
            cy={cy}
            r={radius}
            fill={fill}
            stroke={palette.bg}
            strokeWidth={1.6}
          />
        ),
      )}

      {segments.map(({ slice, fill, pct }, idx) => {
        const y = legendTop + idx * legendRowHeight;
        return (
          <g key={`legend-${slice.label}-${idx}`}>
            <rect
              x={legendX}
              y={y}
              width={12}
              height={12}
              rx={3}
              fill={fill}
              stroke={palette.hairline}
              strokeWidth={1}
            />
            <text
              x={legendX + 20}
              y={y + 10}
              fill={palette.ink}
              fontSize={12}
              fontFamily={SVG_FONT}
            >
              {`${slice.label} (${pct}%)`}
            </text>
          </g>
        );
      })}
    </svg>
  );
}
