// Interactive dual-series SVG runway chart with Grow projected curve, dashed Save baseline,
// translucent Save lift area, and hover/click/range-slider scrubbing.
import { useState } from "react";
import { cn } from "../../lib/utils";

export interface RunwayPoint {
  readonly label: string;
  readonly projected: number;
  readonly baseline: number;
}

export interface RunwayChartProps {
  title: string;
  subtitle?: string;
  points: readonly RunwayPoint[];
  formatValue?: (n: number) => string;
  className?: string;
}

const VIEW_W = 560;
const VIEW_H = 188;
const PAD_L = 16;
const PAD_R = 16;
const PAD_T = 18;
const PAD_B = 26;
const PLOT_W = VIEW_W - PAD_L - PAD_R;
const PLOT_H = VIEW_H - PAD_T - PAD_B;
const GRID_ROWS = [0, 0.33, 0.66, 1] as const;

function defaultFormat(n: number): string {
  return n.toLocaleString("en-US");
}

interface CoordPoint {
  readonly x: number;
  readonly yProjected: number;
  readonly yBaseline: number;
  readonly point: RunwayPoint;
}

function buildCoords(points: readonly RunwayPoint[]): CoordPoint[] {
  if (points.length === 0) return [];
  const all = points.flatMap((p) => [p.projected, p.baseline]);
  const rawMin = Math.min(...all);
  const rawMax = Math.max(...all);
  const span = rawMax - rawMin;
  const pad = span > 0 ? span * 0.12 : Math.max(Math.abs(rawMax) * 0.1, 1);
  const minVal = rawMin - pad;
  const maxVal = rawMax + pad;
  const range = maxVal - minVal || 1;

  const yOf = (value: number) => PAD_T + (1 - (value - minVal) / range) * PLOT_H;
  const xOf = (index: number) =>
    points.length === 1 ? PAD_L + PLOT_W / 2 : PAD_L + (index / (points.length - 1)) * PLOT_W;

  return points.map((point, index) => ({
    x: xOf(index),
    yProjected: yOf(point.projected),
    yBaseline: yOf(point.baseline),
    point,
  }));
}

function polylineOf(coords: readonly CoordPoint[], pick: (c: CoordPoint) => number): string {
  return coords.map((c) => `${c.x.toFixed(1)},${pick(c).toFixed(1)}`).join(" ");
}

function liftPolygonOf(coords: readonly CoordPoint[]): string {
  if (coords.length < 2) return "";
  const top = coords.map((c) => `${c.x.toFixed(1)},${c.yProjected.toFixed(1)}`);
  const bottom = [...coords].reverse().map((c) => `${c.x.toFixed(1)},${c.yBaseline.toFixed(1)}`);
  return [...top, ...bottom].join(" ");
}

function signedDelta(delta: number, formatValue: (n: number) => string): string {
  if (delta === 0) return formatValue(0);
  const prefix = delta > 0 ? "+" : "-";
  return `${prefix}${formatValue(Math.abs(delta))}`;
}

export function RunwayChart({
  title,
  subtitle,
  points,
  formatValue = defaultFormat,
  className,
}: RunwayChartProps) {
  const [selected, setSelected] = useState(() => Math.max(0, points.length - 1));
  const activeIndex = points.length > 0 ? Math.min(Math.max(0, selected), points.length - 1) : 0;
  const coords = buildCoords(points);
  const activeCoord = coords[activeIndex];
  const activePoint = activeCoord?.point;
  const delta = activePoint ? activePoint.projected - activePoint.baseline : 0;
  const stepWidth = coords.length > 1 ? PLOT_W / (coords.length - 1) : PLOT_W;

  return (
    <section
      aria-label={title}
      data-chart="runway"
      className={cn("rounded-sheet bg-paper-2 p-5 shadow-(--shadow-card)", className)}
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="m-0 text-title font-medium text-ink">{title}</h3>
          {subtitle && <p className="mt-0.5 mb-0 text-meta text-ink-3">{subtitle}</p>}
        </div>
        <div className="flex items-center gap-4 text-faint text-ink-3">
          <span className="inline-flex items-center gap-1.5">
            <span aria-hidden="true" className="inline-block size-[7px] rounded-full bg-grow" />
            <span>Projected</span>
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span aria-hidden="true" className="inline-block size-[7px] rounded-full bg-save" />
            <span>Baseline</span>
          </span>
        </div>
      </div>

      {!activePoint ? (
        <p className="mt-4 mb-0 text-meta text-ink-3">No runway points to show yet.</p>
      ) : (
        <>
          <div
            role="status"
            aria-live="polite"
            data-runway-readout=""
            className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-paper bg-paper px-3.5 py-2.5 shadow-(--shadow-line)"
          >
            <span className="text-body font-medium text-ink">{activePoint.label}</span>
            <div className="flex flex-wrap items-center gap-4">
              <span className="inline-flex items-baseline gap-1.5">
                <span aria-hidden="true" className="inline-block size-[7px] rounded-full bg-grow" />
                <span className="text-faint text-ink-3">Projected</span>
                <span
                  data-runway-projected=""
                  className="text-body font-medium text-ink tabular-nums"
                >
                  {formatValue(activePoint.projected)}
                </span>
              </span>
              <span className="inline-flex items-baseline gap-1.5">
                <span aria-hidden="true" className="inline-block size-[7px] rounded-full bg-save" />
                <span className="text-faint text-ink-3">Baseline</span>
                <span
                  data-runway-baseline=""
                  className="text-body font-medium text-ink tabular-nums"
                >
                  {formatValue(activePoint.baseline)}
                </span>
              </span>
              <span
                data-runway-delta=""
                className="rounded-full bg-save-soft px-2 py-0.5 text-faint font-medium text-ink tabular-nums"
              >
                {signedDelta(delta, formatValue)}
              </span>
            </div>
          </div>

          <div className="mt-3">
            <svg
              viewBox={`0 0 ${VIEW_W} ${VIEW_H}`}
              role="img"
              aria-label={`${title} chart`}
              className="block h-44 w-full overflow-visible"
            >
              {GRID_ROWS.map((frac) => {
                const y = PAD_T + frac * PLOT_H;
                return (
                  <line
                    key={frac}
                    x1={PAD_L}
                    x2={VIEW_W - PAD_R}
                    y1={y}
                    y2={y}
                    stroke="var(--color-hair-2)"
                    strokeWidth={1}
                  />
                );
              })}

              {coords.length >= 2 && (
                <polygon
                  data-series="lift"
                  points={liftPolygonOf(coords)}
                  fill="var(--color-save-soft)"
                />
              )}

              {coords.length >= 2 && (
                <polyline
                  data-series="baseline"
                  points={polylineOf(coords, (c) => c.yBaseline)}
                  fill="none"
                  stroke="var(--color-save)"
                  strokeWidth={2}
                  strokeDasharray="5 4"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              )}

              {coords.length >= 2 && (
                <polyline
                  data-series="projected"
                  points={polylineOf(coords, (c) => c.yProjected)}
                  fill="none"
                  stroke="var(--color-grow)"
                  strokeWidth={2.5}
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              )}

              {activeCoord && (
                <>
                  <line
                    x1={activeCoord.x}
                    x2={activeCoord.x}
                    y1={PAD_T}
                    y2={VIEW_H - PAD_B}
                    stroke="var(--color-hair)"
                    strokeWidth={1}
                  />
                  <circle
                    cx={activeCoord.x}
                    cy={activeCoord.yBaseline}
                    r={4}
                    fill="var(--color-save)"
                    stroke="var(--color-paper-2)"
                    strokeWidth={2}
                  />
                  <circle
                    cx={activeCoord.x}
                    cy={activeCoord.yProjected}
                    r={4.5}
                    fill="var(--color-grow)"
                    stroke="var(--color-paper-2)"
                    strokeWidth={2}
                  />
                </>
              )}

              {coords.map((coord, index) => {
                const hitX = Math.max(PAD_L, coord.x - stepWidth / 2);
                const hitRight = Math.min(VIEW_W - PAD_R, coord.x + stepWidth / 2);
                const hitWidth = Math.max(12, hitRight - hitX);
                return (
                  <g key={coord.point.label}>
                    <rect
                      data-runway-hit={index}
                      x={hitX}
                      y={PAD_T}
                      width={hitWidth}
                      height={PLOT_H}
                      fill="transparent"
                      className="cursor-pointer"
                      onPointerEnter={() => setSelected(index)}
                      onClick={() => setSelected(index)}
                    />
                    <text
                      x={coord.x}
                      y={VIEW_H - 6}
                      textAnchor={
                        index === 0 ? "start" : index === coords.length - 1 ? "end" : "middle"
                      }
                      fill={index === activeIndex ? "var(--color-ink)" : "var(--color-ink-3)"}
                      fontSize={11}
                    >
                      {coord.point.label}
                    </text>
                  </g>
                );
              })}
            </svg>
          </div>

          {points.length > 1 && (
            <div className="mt-2 flex items-center gap-3">
              <input
                type="range"
                min={0}
                max={points.length - 1}
                step={1}
                value={activeIndex}
                aria-label={`${title} scrubber`}
                aria-valuetext={`${activePoint.label}: projected ${formatValue(activePoint.projected)}, baseline ${formatValue(activePoint.baseline)}`}
                onChange={(event) => setSelected(Number(event.currentTarget.value))}
                className="h-1.5 w-full cursor-pointer accent-ink"
              />
            </div>
          )}
        </>
      )}
    </section>
  );
}
