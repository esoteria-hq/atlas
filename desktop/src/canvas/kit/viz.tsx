// Additional interactive SVG data visualizations using useCanvasTheme().
import { type ReactNode, useState } from "react";
import { Legend } from "./charts";
import { placed } from "./place";
import { type CanvasTheme, seriesColour, useCanvasTheme } from "./theme";

const WIDTH = 640;
const HEIGHT = 220;
const TOP = 16;
const BOTTOM = 28;
const LEFT = 48;

const plain = (value: number): string =>
  Math.abs(value) >= 1000
    ? value.toLocaleString("en-US", { maximumFractionDigits: 1 })
    : String(Number(value.toFixed(4)));

const largest = (least: number, values: number[]): number =>
  values.reduce((most, value) => Math.max(most, value), least);

const smallest = (most: number, values: number[]): number =>
  values.reduce((least, value) => Math.min(least, value), most);

function tonePaint(
  theme: CanvasTheme,
  tone: "accent" | "grow" | "save" | "danger" | undefined,
): string {
  switch (tone) {
    case "grow":
      return theme.dataviz.categorical[0];
    case "save":
      return theme.dataviz.categorical[1];
    case "danger":
      return theme.dataviz.negative;
    case "accent":
    case undefined:
      return theme.text.accent;
  }
}

export interface AreaPoint {
  label: string;
  value: number;
}

export interface AreaSeries {
  label: string;
  values: number[];
}

export interface AreaChartProps {
  points: AreaPoint[];
  series?: AreaSeries[];
  label?: string;
  ceiling?: number;
  floor?: number;
  unit?: string;
  format?: (value: number) => string;
  stacked?: boolean;
  legend?: boolean;
}

/** Interactive single- or multi-series SVG area chart with hover/focus readout. */
export function AreaChart(props: AreaChartProps): ReactNode {
  const theme = useCanvasTheme();
  const [active, setActive] = useState<number | null>(null);
  const format = props.format ?? ((value: number) => `${plain(value)}${props.unit ?? ""}`);
  const allSeries: AreaSeries[] = [
    { label: props.label ?? "", values: props.points.map((point) => point.value) },
    ...(props.series ?? []),
  ];
  const stacked = props.stacked === true && allSeries.length > 1;
  const count = props.points.length;

  const totals = Array.from({ length: count }, (_, idx) =>
    stacked
      ? allSeries.reduce((sum, entry) => sum + Math.max(0, entry.values[idx] ?? 0), 0)
      : largest(
          0,
          allSeries.map((entry) => entry.values[idx] ?? 0),
        ),
  );
  const floor =
    props.floor ??
    (stacked
      ? 0
      : smallest(
          0,
          allSeries.flatMap((s) => s.values),
        ));
  const ceiling = props.ceiling ?? largest(floor + 1, totals);
  const span = Math.max(1e-9, ceiling - floor);
  const plot = HEIGHT - TOP - BOTTOM;
  const y = (value: number): number => TOP + plot - ((value - floor) / span) * plot;
  const step = count > 1 ? (WIDTH - LEFT - 8) / (count - 1) : 0;
  const x = (index: number): number => LEFT + step * index;
  const baselineY = y(clampValue(0, floor, ceiling));

  const cumulative: number[][] = [];
  for (let s = 0; s < allSeries.length; s += 1) {
    const prev = s > 0 ? cumulative[s - 1] : undefined;
    const entry = allSeries[s];
    const row = Array.from({ length: count }, (_, idx) => {
      const val = entry?.values[idx] ?? 0;
      return stacked ? (prev?.[idx] ?? 0) + Math.max(0, val) : val;
    });
    cumulative.push(row);
  }

  const ticks = [0, 1, 2, 3, 4].map((idx) => floor + ((ceiling - floor) / 4) * idx);
  const legendNames = allSeries.map((entry) => entry.label).filter((name) => name.length > 0);
  const activePoint = active !== null ? props.points[active] : undefined;

  return (
    <div className="ac-card ac-viz" {...placed(props)}>
      <div className="ac-viz-head">
        {props.legend !== false && legendNames.length > 1 ? (
          <Legend names={legendNames} />
        ) : (
          <span className="ac-meta">{props.label ?? ""}</span>
        )}
        <span className="ac-meta ac-viz-readout" aria-live="polite">
          {active !== null && activePoint
            ? `${activePoint.label}: ${allSeries
                .map((s) =>
                  s.label
                    ? `${s.label} ${format(s.values[active] ?? 0)}`
                    : format(s.values[active] ?? 0),
                )
                .join(" · ")}`
            : ""}
        </span>
      </div>
      <svg
        className="ac-chart"
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        role="img"
        aria-label="Area chart"
        onMouseLeave={() => setActive(null)}
      >
        {ticks.map((tick) => (
          <g key={tick}>
            <line className="ac-grid-line" x1={LEFT} x2={WIDTH} y1={y(tick)} y2={y(tick)} />
            <text x={LEFT - 6} y={y(tick) + 4} textAnchor="end">
              {format(tick)}
            </text>
          </g>
        ))}
        {allSeries.map((_, seriesIdx) => {
          const topValues = cumulative[seriesIdx] ?? [];
          const lowerValues = stacked && seriesIdx > 0 ? cumulative[seriesIdx - 1] : undefined;
          if (topValues.length === 0) return null;
          const topLine = topValues
            .map((val, idx) => `${idx === 0 ? "M" : "L"}${x(idx)},${y(val)}`)
            .join(" ");
          const bottomReturn = lowerValues
            ? [...lowerValues]
                .reverse()
                .map((val, rev) => `L${x(count - 1 - rev)},${y(val)}`)
                .join(" ")
            : `L${x(count - 1)},${baselineY} L${x(0)},${baselineY}`;
          const color = seriesColour(theme, seriesIdx);
          return (
            <g key={seriesIdx}>
              <path
                d={`${topLine} ${bottomReturn} Z`}
                fill={`${color}${theme.dataviz.areaAlpha}`}
              />
              <path d={topLine} fill="none" stroke={color} strokeWidth={2} />
            </g>
          );
        })}
        {active !== null && (
          <line
            className="ac-axis"
            x1={x(active)}
            x2={x(active)}
            y1={TOP}
            y2={TOP + plot}
            strokeDasharray="3 3"
          />
        )}
        {props.points.map((point, idx) => {
          const bandW = count > 1 ? step : WIDTH - LEFT;
          const hitX = count > 1 ? Math.max(LEFT, x(idx) - bandW / 2) : LEFT;
          const isFocus = active === idx;
          return (
            <g key={idx}>
              <text x={x(idx)} y={HEIGHT - 8} textAnchor="middle">
                {point.label}
              </text>
              {allSeries.map((_, sIdx) => {
                const val = cumulative[sIdx]?.[idx] ?? 0;
                return (
                  <circle
                    key={sIdx}
                    cx={x(idx)}
                    cy={y(val)}
                    r={isFocus ? 4.5 : 2.5}
                    fill={seriesColour(theme, sIdx)}
                    stroke={isFocus ? theme.bg.base : undefined}
                    strokeWidth={isFocus ? 1.5 : undefined}
                  />
                );
              })}
              <rect
                x={hitX}
                y={TOP}
                width={bandW}
                height={plot}
                fill="transparent"
                tabIndex={0}
                aria-label={`${point.label}: ${format(point.value)}`}
                onMouseEnter={() => setActive(idx)}
                onFocus={() => setActive(idx)}
                onBlur={() => setActive(null)}
              >
                <title>{`${point.label}: ${format(point.value)}`}</title>
              </rect>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

function clampValue(value: number, floor: number, ceiling: number): number {
  return Math.min(ceiling, Math.max(floor, value));
}

export interface TreemapItem {
  label: string;
  value: number;
  display?: string;
  group?: string;
  detail?: string;
}

export interface TreemapProps {
  items: TreemapItem[];
  format?: (value: number) => string;
  height?: number;
}

interface RectBox {
  x: number;
  y: number;
  w: number;
  h: number;
  item: TreemapItem;
  index: number;
}

function sliceTreemap(
  entries: ReadonlyArray<{ item: TreemapItem; index: number; value: number }>,
  x: number,
  y: number,
  w: number,
  h: number,
  out: RectBox[],
): void {
  if (entries.length === 0 || w <= 0 || h <= 0) return;
  if (entries.length === 1) {
    const only = entries[0];
    if (only) out.push({ x, y, w, h, item: only.item, index: only.index });
    return;
  }
  const total = entries.reduce((sum, each) => sum + each.value, 0);
  if (total <= 0) return;

  let split = 0;
  let running = 0;
  const half = total / 2;
  for (let i = 0; i < entries.length - 1; i += 1) {
    running += entries[i]?.value ?? 0;
    split = i + 1;
    if (running >= half) break;
  }
  const firstHalf = entries.slice(0, split);
  const secondHalf = entries.slice(split);
  const firstRatio = firstHalf.reduce((sum, each) => sum + each.value, 0) / total;

  if (w >= h) {
    const w1 = w * firstRatio;
    sliceTreemap(firstHalf, x, y, w1, h, out);
    sliceTreemap(secondHalf, x + w1, y, w - w1, h, out);
  } else {
    const h1 = h * firstRatio;
    sliceTreemap(firstHalf, x, y, w, h1, out);
    sliceTreemap(secondHalf, x, y + h1, w, h - h1, out);
  }
}

/** Proportional hierarchical area tiles with group colours and hover/click readout. */
export function Treemap(props: TreemapProps): ReactNode {
  const theme = useCanvasTheme();
  const [selected, setSelected] = useState<number | null>(null);
  const format = props.format ?? plain;
  const chartHeight = props.height ?? 260;

  const positive = props.items
    .map((item, index) => ({ item, index, value: Math.max(0, item.value) }))
    .filter((entry) => entry.value > 0)
    .sort((a, b) => b.value - a.value);
  const total = positive.reduce((sum, entry) => sum + entry.value, 0) || 1;
  const groups = [...new Set(positive.map((entry) => entry.item.group ?? entry.item.label))];
  const rects: RectBox[] = [];
  sliceTreemap(positive, 0, 0, WIDTH, chartHeight, rects);

  const activeBox = selected !== null ? rects.find((box) => box.index === selected) : undefined;

  return (
    <div className="ac-card ac-viz" {...placed(props)}>
      <svg
        className="ac-chart"
        viewBox={`0 0 ${WIDTH} ${chartHeight}`}
        role="img"
        aria-label="Treemap chart"
      >
        {rects.map((box) => {
          const groupIdx = groups.indexOf(box.item.group ?? box.item.label);
          const color = seriesColour(theme, Math.max(0, groupIdx));
          const display = box.item.display ?? format(box.item.value);
          const isFocus = selected === box.index;
          const showLabel = box.w > 64 && box.h > 28;
          const showValue = box.w > 64 && box.h > 44;
          return (
            <g
              key={box.index}
              className="ac-treemap-tile"
              role="button"
              tabIndex={0}
              aria-label={`${box.item.label}: ${display}`}
              onMouseEnter={() => setSelected(box.index)}
              onFocus={() => setSelected(box.index)}
              onClick={() => setSelected(box.index)}
              onKeyDown={(event) => {
                if (event.key === "Enter" || event.key === " ") {
                  event.preventDefault();
                  setSelected(box.index);
                }
              }}
              style={{ cursor: "pointer" }}
            >
              <rect
                x={box.x + 1}
                y={box.y + 1}
                width={Math.max(0, box.w - 2)}
                height={Math.max(0, box.h - 2)}
                rx={4}
                fill={color}
                fillOpacity={isFocus ? 0.92 : 0.72}
                stroke={isFocus ? theme.border.focus : theme.bg.base}
                strokeWidth={isFocus ? 2 : 1.5}
              >
                <title>{`${box.item.label}: ${display}`}</title>
              </rect>
              {showLabel && (
                <text
                  x={box.x + 8}
                  y={box.y + 18}
                  style={{ fill: theme.text.onColor, fontSize: 12, fontWeight: 600 }}
                >
                  {box.item.label}
                </text>
              )}
              {showValue && (
                <text
                  x={box.x + 8}
                  y={box.y + 34}
                  style={{ fill: theme.text.onColor, fontSize: 11, opacity: 0.9 }}
                >
                  {display}
                </text>
              )}
            </g>
          );
        })}
      </svg>
      <div className="ac-viz-readout ac-meta" aria-live="polite">
        {activeBox
          ? `${activeBox.item.label} · ${activeBox.item.display ?? format(activeBox.item.value)} (${((activeBox.item.value / total) * 100).toFixed(1)}%)${activeBox.item.detail ? ` · ${activeBox.item.detail}` : ""}`
          : `${positive.length} segment${positive.length === 1 ? "" : "s"}`}
      </div>
    </div>
  );
}

export interface FunnelStage {
  label: string;
  value: number;
  display?: string;
  detail?: string;
}

export interface FunnelChartProps {
  stages: FunnelStage[];
  format?: (value: number) => string;
}

/** Sequential conversion funnel with proportional bands and stage-to-stage drop-off. */
export function FunnelChart(props: FunnelChartProps): ReactNode {
  const theme = useCanvasTheme();
  const [active, setActive] = useState<number | null>(null);
  const format = props.format ?? plain;
  const stages = props.stages;
  const maxVal = largest(
    1,
    stages.map((stage) => Math.max(0, stage.value)),
  );
  const rowH = 44;
  const gap = 10;
  const barX = 160;
  const barMaxW = 320;
  const totalH = Math.max(60, stages.length * (rowH + gap) - gap + 12);
  const activeStage = active !== null ? stages[active] : undefined;

  return (
    <div className="ac-card ac-viz ac-funnel" {...placed(props)}>
      <svg
        className="ac-chart"
        viewBox={`0 0 ${WIDTH} ${totalH}`}
        role="img"
        aria-label="Funnel chart"
      >
        {stages.map((stage, idx) => {
          const val = Math.max(0, stage.value);
          const w = Math.max(8, (val / maxVal) * barMaxW);
          const yTop = 6 + idx * (rowH + gap);
          const xLeft = barX + (barMaxW - w) / 2;
          const prev = idx > 0 ? stages[idx - 1] : undefined;
          const prevW = prev ? Math.max(8, (Math.max(0, prev.value) / maxVal) * barMaxW) : w;
          const prevLeft = barX + (barMaxW - prevW) / 2;
          const prevBottom = yTop - gap;
          const overallPct = ((val / maxVal) * 100).toFixed(0);
          const stepPct =
            prev && prev.value > 0 ? `${((val / prev.value) * 100).toFixed(0)}% step` : "";
          const isFocus = active === idx;
          const barFill = seriesColour(theme, idx % 3);

          return (
            <g
              key={idx}
              role="button"
              tabIndex={0}
              aria-label={`${stage.label}: ${stage.display ?? format(val)}`}
              onMouseEnter={() => setActive(idx)}
              onFocus={() => setActive(idx)}
              onClick={() => setActive(idx)}
              onKeyDown={(event) => {
                if (event.key === "Enter" || event.key === " ") {
                  event.preventDefault();
                  setActive(idx);
                }
              }}
              style={{ cursor: "pointer" }}
            >
              {idx > 0 && (
                <polygon
                  points={`${prevLeft},${prevBottom} ${prevLeft + prevW},${prevBottom} ${xLeft + w},${yTop} ${xLeft},${yTop}`}
                  fill={`${theme.dataviz.categorical[0]}${theme.dataviz.bandAlpha}`}
                />
              )}
              <text
                x={barX - 12}
                y={yTop + rowH / 2 + 4}
                textAnchor="end"
                style={{ fill: theme.text.primary, fontSize: 12, fontWeight: isFocus ? 600 : 500 }}
              >
                {stage.label}
              </text>
              <rect
                x={xLeft}
                y={yTop}
                width={w}
                height={rowH}
                rx={6}
                fill={barFill}
                fillOpacity={isFocus ? 0.95 : 0.8}
                stroke={isFocus ? theme.border.focus : undefined}
                strokeWidth={isFocus ? 1.5 : undefined}
              />
              <text
                x={barX + barMaxW + 12}
                y={yTop + rowH / 2 + 4}
                style={{ fill: theme.text.primary, fontSize: 12 }}
              >
                {`${stage.display ?? format(val)} · ${overallPct}%${stepPct ? ` (${stepPct})` : ""}`}
              </text>
            </g>
          );
        })}
      </svg>
      {activeStage && (
        <div className="ac-viz-readout ac-meta" aria-live="polite">
          {`${activeStage.label}: ${activeStage.display ?? format(activeStage.value)}${activeStage.detail ? ` · ${activeStage.detail}` : ""}`}
        </div>
      )}
    </div>
  );
}

export type GaugeTone = "accent" | "grow" | "save" | "danger";

export interface GaugeProps {
  value: number;
  min?: number;
  max?: number;
  label: string;
  display?: string;
  target?: number;
  tone?: GaugeTone;
  format?: (value: number) => string;
}

/** Semicircular SVG progress gauge with optional target marker. */
export function Gauge(props: GaugeProps): ReactNode {
  const theme = useCanvasTheme();
  const min = props.min ?? 0;
  const max = props.max ?? 100;
  const span = Math.max(1e-9, max - min);
  const ratio = clampValue((props.value - min) / span, 0, 1);
  const format = props.format ?? plain;
  const shown = props.display ?? format(props.value);
  const fill = tonePaint(theme, props.tone ?? "grow");

  const cx = 120;
  const cy = 112;
  const r = 84;
  const arcPoint = (fraction: number): [number, number] => {
    const angle = Math.PI + fraction * Math.PI;
    return [cx + Math.cos(angle) * r, cy + Math.sin(angle) * r];
  };
  const [sx, sy] = arcPoint(0);
  const [ex, ey] = arcPoint(1);
  const [vx, vy] = arcPoint(ratio);
  const trackD = `M${sx},${sy} A${r},${r} 0 0 1 ${ex},${ey}`;
  const valueD = `M${sx},${sy} A${r},${r} 0 0 1 ${vx},${vy}`;

  const targetRatio =
    props.target !== undefined ? clampValue((props.target - min) / span, 0, 1) : null;
  const targetAngle = targetRatio !== null ? Math.PI + targetRatio * Math.PI : null;

  return (
    <div className="ac-card ac-viz ac-gauge" {...placed(props)}>
      <svg
        width={240}
        height={144}
        viewBox="0 0 240 144"
        role="img"
        aria-label={`${props.label}: ${shown}`}
      >
        <path
          d={trackD}
          fill="none"
          stroke={theme.dataviz.singleSeriesRest}
          strokeWidth={14}
          strokeLinecap="round"
        />
        {ratio > 0 && (
          <path d={valueD} fill="none" stroke={fill} strokeWidth={14} strokeLinecap="round" />
        )}
        {targetAngle !== null && (
          <line
            x1={cx + Math.cos(targetAngle) * (r - 11)}
            y1={cy + Math.sin(targetAngle) * (r - 11)}
            x2={cx + Math.cos(targetAngle) * (r + 11)}
            y2={cy + Math.sin(targetAngle) * (r + 11)}
            stroke={theme.text.primary}
            strokeWidth={2}
          />
        )}
        <text
          x={cx}
          y={cy - 10}
          textAnchor="middle"
          style={{ fill: theme.text.primary, fontSize: 24, fontWeight: 600 }}
        >
          {shown}
        </text>
        <text
          x={cx}
          y={cy + 10}
          textAnchor="middle"
          style={{ fill: theme.text.secondary, fontSize: 12 }}
        >
          {props.label}
        </text>
        <text
          x={cx - r}
          y={cy + 22}
          textAnchor="middle"
          style={{ fill: theme.text.tertiary, fontSize: 11 }}
        >
          {format(min)}
        </text>
        <text
          x={cx + r}
          y={cy + 22}
          textAnchor="middle"
          style={{ fill: theme.text.tertiary, fontSize: 11 }}
        >
          {format(max)}
        </text>
      </svg>
    </div>
  );
}

export interface SparklineProps {
  values: number[];
  labels?: string[];
  label?: string;
  format?: (value: number) => string;
  tone?: GaugeTone;
  showArea?: boolean;
  width?: number;
  height?: number;
}

/** Compact inline SVG sparkline for tables, rows, and headline cards. */
export function Sparkline(props: SparklineProps): ReactNode {
  const theme = useCanvasTheme();
  const [active, setActive] = useState<number | null>(null);
  const w = props.width ?? 120;
  const h = props.height ?? 32;
  const pad = 4;
  const values = props.values;
  const format = props.format ?? plain;
  const color = tonePaint(theme, props.tone ?? "grow");

  const min = smallest(values[0] ?? 0, values);
  const max = largest(values[0] ?? 1, values);
  const span = Math.max(1e-9, max - min);
  const x = (idx: number): number =>
    values.length > 1 ? pad + (idx / (values.length - 1)) * (w - pad * 2) : w / 2;
  const y = (val: number): number => h - pad - ((val - min) / span) * (h - pad * 2);

  const linePath = values
    .map((val, idx) => `${idx === 0 ? "M" : "L"}${x(idx).toFixed(1)},${y(val).toFixed(1)}`)
    .join(" ");
  const areaPath =
    values.length > 1
      ? `${linePath} L${x(values.length - 1).toFixed(1)},${h - pad} L${x(0).toFixed(1)},${h - pad} Z`
      : "";
  const focusIdx = active !== null ? active : values.length - 1;
  const focusVal = values[focusIdx];
  const focusLabel = props.labels?.[focusIdx];

  return (
    <span className="ac-viz ac-sparkline" {...placed(props)} onMouseLeave={() => setActive(null)}>
      <svg
        width={w}
        height={h}
        viewBox={`0 0 ${w} ${h}`}
        role="img"
        aria-label={props.label ?? "Sparkline"}
      >
        {props.showArea !== false && areaPath && (
          <path d={areaPath} fill={`${color}${theme.dataviz.areaAlpha}`} />
        )}
        {linePath && <path d={linePath} fill="none" stroke={color} strokeWidth={1.6} />}
        {focusVal !== undefined && (
          <circle cx={x(focusIdx)} cy={y(focusVal)} r={2.5} fill={color} />
        )}
        {values.map((val, idx) => {
          const hitW = values.length > 1 ? (w - pad * 2) / values.length : w;
          const ptLabel = props.labels?.[idx];
          return (
            <rect
              key={idx}
              x={Math.max(0, x(idx) - hitW / 2)}
              y={0}
              width={hitW}
              height={h}
              fill="transparent"
              tabIndex={0}
              aria-label={`${ptLabel ? `${ptLabel}: ` : ""}${format(val)}`}
              onMouseEnter={() => setActive(idx)}
              onFocus={() => setActive(idx)}
              onBlur={() => setActive(null)}
            >
              <title>{`${ptLabel ? `${ptLabel}: ` : ""}${format(val)}`}</title>
            </rect>
          );
        })}
      </svg>
      {active !== null && focusVal !== undefined && (
        <span className="ac-meta">
          {focusLabel ? `${focusLabel}: ${format(focusVal)}` : format(focusVal)}
        </span>
      )}
    </span>
  );
}
