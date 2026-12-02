// Charts, drawn as SVG from the theme's data colours: bars, columns, series of columns, lines, a
// pie, stacked bars, a scatter, a heatmap, a calendar heatmap and a legend. Three series hues,
// then gray; one emphasised bar in the accent, the rest quiet.
import type { ReactNode } from "react";
import { placed } from "./place";
import { seriesColour, useCanvasTheme } from "./theme";

const WIDTH = 640;
const plain = (value: number): string =>
  Math.abs(value) >= 1000
    ? value.toLocaleString("en-US", { maximumFractionDigits: 1 })
    : String(value);

/** The largest of `values`, and at least `least`: folded, as spreading a big export's values into
 * `Math.max` overflows the stack. */
const largest = (least: number, values: number[]): number =>
  values.reduce((most, value) => Math.max(most, value), least);

/** The smallest of `values`, and at most `most`. */
const smallest = (most: number, values: number[]): number =>
  values.reduce((least, value) => Math.min(least, value), most);

export function Legend(props: {
  names: string[];
  comparison?: number[];
  dots?: boolean;
}): ReactNode {
  const theme = useCanvasTheme();
  return (
    <div className="ac-legend" {...placed(props)}>
      {props.names.map((name, index) => (
        <span key={name}>
          <i
            className="ac-swatch"
            data-dot={props.dots === true}
            style={{ background: seriesColour(theme, index) }}
          />
          {name}
          {props.comparison?.[index] !== undefined && (
            <b className="ac-meta">{plain(props.comparison[index] ?? 0)}</b>
          )}
        </span>
      ))}
    </div>
  );
}

export interface Bar {
  label: string;
  value: number;
  display: string;
  meta?: string;
}

/** Horizontal bars, longest first as given; `emphasis` is the one bar in the accent. */
export function Bars(props: { bars: Bar[]; emphasis?: number | "none" }): ReactNode {
  const theme = useCanvasTheme();
  const most = largest(
    1,
    props.bars.map((bar) => Math.abs(bar.value)),
  );
  const emphasis = props.emphasis ?? 0;
  return (
    <div className="ac-card ac-bars" role="img" aria-label="Bar chart" {...placed(props)}>
      {props.bars.map((bar, index) => (
        <div key={index} style={{ display: "contents" }} data-canvas-row={index}>
          <span>
            {bar.label}
            {bar.meta && <span className="ac-meta"> {bar.meta}</span>}
          </span>
          <span className="ac-bar-track">
            <span
              className="ac-bar"
              style={{
                display: "block",
                width: `${(Math.abs(bar.value) / most) * 100}%`,
                background:
                  bar.value < 0
                    ? theme.dataviz.negative
                    : emphasis === "none" || emphasis === index
                      ? theme.dataviz.categorical[0]
                      : theme.dataviz.singleSeriesRest,
              }}
            />
          </span>
          <span className="ac-bar-value">{bar.display}</span>
        </div>
      ))}
    </div>
  );
}

export interface ColumnPoint {
  label: string;
  value: number;
  display?: string;
}

export function Columns(props: { points: ColumnPoint[]; emphasis?: number | "none" }): ReactNode {
  const series = [{ name: "", values: props.points.map((point) => point.value) }];
  return (
    <div {...placed(props)}>
      <ColumnSeries
        labels={props.points.map((point) => point.label)}
        series={series}
        legend={false}
        displays={props.points.map((point) => point.display ?? plain(point.value))}
        emphasis={props.emphasis ?? "none"}
      />
    </div>
  );
}

export interface ColumnSeriesEntry {
  name: string;
  values: number[];
}

export interface ReferenceLine {
  value: number;
  label: string;
}

const HEIGHT = 220;
const TOP = 16;
const BOTTOM = 28;
const LEFT = 44;

function ticks(floor: number, ceiling: number): number[] {
  const step = (ceiling - floor) / 4;
  return [0, 1, 2, 3, 4].map((index) => floor + step * index);
}

/** A chart's five gridlines from `floor` to `ceiling`, each with its value at the left. */
function Gridlines(props: {
  floor: number;
  ceiling: number;
  y: (value: number) => number;
  format: (value: number) => string;
}): ReactNode {
  return ticks(props.floor, props.ceiling).map((tick) => (
    <g key={tick}>
      <line className="ac-grid-line" x1={LEFT} x2={WIDTH} y1={props.y(tick)} y2={props.y(tick)} />
      <text x={LEFT - 6} y={props.y(tick) + 4} textAnchor="end">
        {props.format(tick)}
      </text>
    </g>
  ));
}

/** A dashed line across the plot at a value, named at its right end. */
function ReferenceMark({ reference, y }: { reference: ReferenceLine; y: number }): ReactNode {
  return (
    <g>
      <line className="ac-axis" strokeDasharray="4 3" x1={LEFT} x2={WIDTH} y1={y} y2={y} />
      <text x={WIDTH} y={y - 4} textAnchor="end">
        {reference.label}
      </text>
    </g>
  );
}

export function ColumnSeries(props: {
  labels: string[];
  series: ColumnSeriesEntry[];
  stacked?: boolean;
  ceiling?: number;
  unit?: string;
  format?: (value: number) => string;
  reference?: ReferenceLine;
  legend?: boolean;
  /** For `Columns`: each column's words, and the one column in the accent. */
  displays?: string[];
  emphasis?: number | "none";
}): ReactNode {
  const format = props.format ?? ((value: number) => `${plain(value)}${props.unit ?? ""}`);
  const totals = props.labels.map((_, index) =>
    props.stacked
      ? props.series.reduce((sum, entry) => sum + Math.max(0, entry.values[index] ?? 0), 0)
      : largest(
          0,
          props.series.map((entry) => entry.values[index] ?? 0),
        ),
  );
  const ceiling = props.ceiling ?? largest(Math.max(1, props.reference?.value ?? 0), totals);
  const plot = HEIGHT - TOP - BOTTOM;
  const y = (value: number): number => TOP + plot - (value / ceiling) * plot;
  const band = (WIDTH - LEFT) / Math.max(1, props.labels.length);
  const groups = props.stacked ? 1 : props.series.length;
  const width = Math.min(40, (band * 0.7) / groups);
  return (
    <div className="ac-card" {...placed(props)}>
      {props.legend !== false && props.series.length > 1 && (
        <Legend names={props.series.map((entry) => entry.name)} />
      )}
      <svg
        className="ac-chart"
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        role="img"
        aria-label="Column chart"
      >
        <Gridlines floor={0} ceiling={ceiling} y={y} format={format} />
        {props.labels.map((label, index) => {
          const middle = LEFT + band * index + band / 2;
          return (
            <g key={index} data-canvas-row={index}>
              <ColumnBars
                label={label}
                index={index}
                series={props.series}
                stacked={props.stacked === true}
                emphasis={props.emphasis}
                x={middle}
                width={width}
                y={y}
                format={format}
              />
              {props.displays?.[index] && (
                <text
                  className="ac-value"
                  x={middle}
                  y={y(totals[index] ?? 0) - 6}
                  textAnchor="middle"
                >
                  {props.displays[index]}
                </text>
              )}
              <text x={middle} y={HEIGHT - 8} textAnchor="middle">
                {label}
              </text>
            </g>
          );
        })}
        {props.reference && (
          <ReferenceMark reference={props.reference} y={y(props.reference.value)} />
        )}
      </svg>
    </div>
  );
}

/** One label's columns, side by side or stacked, centred on `x`; with `emphasis`, every other
 * label's in the series' rest colour. */
function ColumnBars(props: {
  label: string;
  index: number;
  series: ColumnSeriesEntry[];
  stacked: boolean;
  emphasis: number | "none" | undefined;
  x: number;
  width: number;
  y: (value: number) => number;
  format: (value: number) => string;
}): ReactNode {
  const theme = useCanvasTheme();
  const { index, width, y } = props;
  const groups = props.stacked ? 1 : props.series.length;
  const muted =
    props.emphasis !== undefined && props.emphasis !== "none" && props.emphasis !== index;
  let base = 0;
  return props.series.map((entry, seriesIndex) => {
    const value = Math.max(0, entry.values[index] ?? 0);
    const x = props.stacked
      ? props.x - width / 2
      : props.x - (width * groups) / 2 + width * seriesIndex;
    const top = y(base + value);
    const height = y(base) - top;
    if (props.stacked) base += value;
    return (
      <rect
        key={seriesIndex}
        x={x}
        y={top}
        width={width - 2}
        height={height}
        rx={2}
        fill={muted ? theme.dataviz.singleSeriesRest : seriesColour(theme, seriesIndex)}
      >
        <title>{`${entry.name ? `${entry.name}, ` : ""}${props.label}: ${props.format(value)}`}</title>
      </rect>
    );
  });
}

export interface LinePoint {
  label: string;
  value: number;
}

export interface LineSeries {
  label: string;
  values: number[];
}

export interface LineAnnotation {
  at: number | "zero";
  label: string;
  line?: number;
  value?: number;
}

export function LineChart(props: {
  points: LinePoint[];
  ceiling: number;
  floor?: number;
  unit?: string;
  format?: (value: number) => string;
  lines?: LineSeries[];
  secondary?: { label: string; values: number[] };
  /** The first line's name, and the secondary's. */
  labels?: [string, string?];
  annotations?: LineAnnotation[];
  legend?: boolean;
}): ReactNode {
  const theme = useCanvasTheme();
  const floor = props.floor ?? 0;
  const format = props.format ?? ((value: number) => `${plain(value)}${props.unit ?? ""}`);
  const plot = HEIGHT - TOP - BOTTOM;
  const span = Math.max(1e-9, props.ceiling - floor);
  const y = (value: number): number => TOP + plot - ((value - floor) / span) * plot;
  const step = (WIDTH - LEFT) / Math.max(1, props.points.length - 1);
  const x = (index: number): number => LEFT + step * index;
  const all: LineSeries[] = [
    { label: props.labels?.[0] ?? "", values: props.points.map((point) => point.value) },
    ...(props.lines ?? []),
  ];
  const path = (values: number[]): string =>
    values.map((value, index) => `${index ? "L" : "M"}${x(index)},${y(value)}`).join(" ");
  const names = [
    ...all.map((line) => line.label),
    ...(props.secondary ? [props.labels?.[1] ?? props.secondary.label] : []),
  ].filter((name) => name);
  return (
    <div className="ac-card" {...placed(props)}>
      {props.legend !== false && names.length > 1 && <Legend names={names} />}
      <svg
        className="ac-chart"
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        role="img"
        aria-label="Line chart"
      >
        <Gridlines floor={floor} ceiling={props.ceiling} y={y} format={format} />
        {all.map((line, index) => (
          <path
            key={index}
            d={path(line.values)}
            fill="none"
            stroke={seriesColour(theme, index)}
            strokeWidth={2}
          />
        ))}
        {props.secondary && (
          <path
            d={path(props.secondary.values)}
            fill="none"
            stroke={theme.dataviz.other}
            strokeDasharray="4 3"
            strokeWidth={1.5}
          />
        )}
        {props.points.map((point, index) => (
          <g key={index}>
            <circle cx={x(index)} cy={y(point.value)} r={3} fill={seriesColour(theme, 0)}>
              <title>{`${point.label}: ${format(point.value)}`}</title>
            </circle>
            <text x={x(index)} y={HEIGHT - 8} textAnchor="middle">
              {point.label}
            </text>
          </g>
        ))}
        {props.annotations?.map((note, index) => {
          const at = note.at === "zero" ? 0 : note.at;
          const value = note.value ?? all[note.line ?? 0]?.values[at] ?? floor;
          return (
            <g key={index}>
              <line
                className="ac-axis"
                x1={x(at)}
                x2={x(at)}
                y1={TOP}
                y2={TOP + plot}
                strokeDasharray="2 3"
              />
              <text className="ac-value" x={x(at) + 4} y={y(value) - 8}>
                {note.label}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

export interface PiePart {
  label: string;
  value: number;
  display?: string;
}

export function Pie(props: {
  parts: PiePart[];
  /** The total in the middle: true sums the parts. */
  total?: boolean | number | string;
  label?: string;
}): ReactNode {
  const theme = useCanvasTheme();
  const sum = props.parts.reduce((total, part) => total + Math.max(0, part.value), 0) || 1;
  const radius = 80;
  let turned = -Math.PI / 2;
  const middle =
    props.total === true ? plain(sum) : props.total === false ? undefined : props.total;
  return (
    <div
      className="ac-card"
      style={{ display: "flex", gap: 24, alignItems: "center", flexWrap: "wrap" }}
      {...placed(props)}
    >
      <svg
        width={200}
        height={200}
        viewBox="-100 -100 200 200"
        role="img"
        aria-label={props.label ?? "Pie chart"}
      >
        {props.parts.map((part, index) => {
          const angle = (Math.max(0, part.value) / sum) * Math.PI * 2;
          const start = turned;
          turned += angle;
          const large = angle > Math.PI ? 1 : 0;
          const [x1, y1] = [Math.cos(start) * radius, Math.sin(start) * radius];
          const [x2, y2] = [Math.cos(turned) * radius, Math.sin(turned) * radius];
          const d =
            angle >= Math.PI * 2 - 1e-6
              ? `M0,${-radius} A${radius},${radius} 0 1 1 0,${radius} A${radius},${radius} 0 1 1 0,${-radius} Z`
              : `M0,0 L${x1},${y1} A${radius},${radius} 0 ${large} 1 ${x2},${y2} Z`;
          return (
            <path
              key={index}
              d={d}
              fill={seriesColour(theme, index)}
              stroke={theme.bg.base}
              strokeWidth={2}
            >
              <title>{`${part.label}: ${part.display ?? plain(part.value)}`}</title>
            </path>
          );
        })}
        {middle !== undefined && (
          <>
            <circle r={48} fill={theme.bg.base} />
            <text
              textAnchor="middle"
              y={6}
              style={{ fill: theme.text.primary, fontSize: 18, fontWeight: 600 }}
            >
              {middle}
            </text>
          </>
        )}
      </svg>
      <div className="ac-legend" style={{ flexDirection: "column" }}>
        {props.parts.map((part, index) => (
          <span key={index}>
            <i className="ac-swatch" style={{ background: seriesColour(theme, index) }} />
            {part.label}
            <b className="ac-meta">{part.display ?? plain(part.value)}</b>
          </span>
        ))}
      </div>
    </div>
  );
}

export interface StackedBar {
  label: string;
  values: number[];
  display?: string;
}

export function StackedBars(props: { series: string[]; bars: StackedBar[] }): ReactNode {
  const theme = useCanvasTheme();
  const most = largest(
    1,
    props.bars.map((bar) => bar.values.reduce((sum, value) => sum + Math.max(0, value), 0)),
  );
  return (
    <div className="ac-card" {...placed(props)}>
      <Legend names={props.series} />
      <div className="ac-bars" style={{ marginTop: 8 }}>
        {props.bars.map((bar, index) => {
          const total = bar.values.reduce((sum, value) => sum + Math.max(0, value), 0);
          return (
            <div key={index} style={{ display: "contents" }} data-canvas-row={index}>
              <span>{bar.label}</span>
              <span
                className="ac-bar-track"
                style={{ display: "flex", width: `${(total / most) * 100}%` }}
              >
                {bar.values.map((value, part) => (
                  <span
                    key={part}
                    className="ac-bar"
                    title={`${props.series[part] ?? ""}: ${plain(value)}`}
                    style={{
                      flex: Math.max(0, value),
                      background: seriesColour(theme, part),
                      borderRadius: 0,
                    }}
                  />
                ))}
              </span>
              <span className="ac-bar-value">{bar.display ?? plain(total)}</span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

export interface ScatterMeasure {
  name?: string;
  unit?: string;
  format?: (value: number) => string;
}

export interface ScatterAxis extends ScatterMeasure {
  floor?: number;
  ceiling?: number;
}

export interface ScatterPoint {
  x: number;
  y: number;
  label?: string;
  size?: number;
  series?: string;
}

export function Scatter(props: {
  points: ScatterPoint[];
  x?: ScatterAxis;
  y?: ScatterAxis;
  size?: ScatterMeasure;
  trend?: boolean;
  legend?: boolean;
}): ReactNode {
  const theme = useCanvasTheme();
  const xs = props.points.map((point) => point.x);
  const ys = props.points.map((point) => point.y);
  const xFloor = props.x?.floor ?? smallest(0, xs);
  const xCeiling = props.x?.ceiling ?? largest(1, xs);
  const yFloor = props.y?.floor ?? smallest(0, ys);
  const yCeiling = props.y?.ceiling ?? largest(1, ys);
  const plot = HEIGHT - TOP - BOTTOM;
  const sx = (value: number): number =>
    LEFT + ((value - xFloor) / Math.max(1e-9, xCeiling - xFloor)) * (WIDTH - LEFT - 8);
  const sy = (value: number): number =>
    TOP + plot - ((value - yFloor) / Math.max(1e-9, yCeiling - yFloor)) * plot;
  const series = [...new Set(props.points.map((point) => point.series ?? ""))];
  const biggest = largest(
    1,
    props.points.map((point) => point.size ?? 1),
  );
  const fx = props.x?.format ?? ((value: number) => `${plain(value)}${props.x?.unit ?? ""}`);
  const fy = props.y?.format ?? ((value: number) => `${plain(value)}${props.y?.unit ?? ""}`);
  let trend: ReactNode = null;
  if (props.trend && props.points.length > 1) {
    const n = props.points.length;
    const mx = xs.reduce((a, b) => a + b, 0) / n;
    const my = ys.reduce((a, b) => a + b, 0) / n;
    const slope =
      xs.reduce((sum, x, index) => sum + (x - mx) * ((ys[index] ?? 0) - my), 0) /
      Math.max(
        1e-9,
        xs.reduce((sum, x) => sum + (x - mx) ** 2, 0),
      );
    const at = (x: number): number => my + slope * (x - mx);
    trend = (
      <line
        className="ac-axis"
        strokeDasharray="4 3"
        x1={sx(xFloor)}
        y1={sy(at(xFloor))}
        x2={sx(xCeiling)}
        y2={sy(at(xCeiling))}
      />
    );
  }
  return (
    <div className="ac-card" {...placed(props)}>
      {props.legend !== false && series.length > 1 && <Legend names={series} dots />}
      <svg
        className="ac-chart"
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        role="img"
        aria-label="Scatter chart"
      >
        {ticks(yFloor, yCeiling).map((tick) => (
          <g key={tick}>
            <line className="ac-grid-line" x1={LEFT} x2={WIDTH} y1={sy(tick)} y2={sy(tick)} />
            <text x={LEFT - 6} y={sy(tick) + 4} textAnchor="end">
              {fy(tick)}
            </text>
          </g>
        ))}
        {ticks(xFloor, xCeiling).map((tick) => (
          <text key={tick} x={sx(tick)} y={HEIGHT - 8} textAnchor="middle">
            {fx(tick)}
          </text>
        ))}
        {trend}
        {props.points.map((point, index) => (
          <circle
            key={index}
            cx={sx(point.x)}
            cy={sy(point.y)}
            r={3 + ((point.size ?? 1) / biggest) * (props.size ? 9 : 1)}
            fill={seriesColour(theme, series.indexOf(point.series ?? ""))}
            fillOpacity={0.85}
          >
            <title>{`${point.label ? `${point.label}: ` : ""}${fx(point.x)}, ${fy(point.y)}`}</title>
          </circle>
        ))}
        {props.x?.name && (
          <text x={WIDTH} y={HEIGHT - 20} textAnchor="end">
            {props.x.name}
          </text>
        )}
        {props.y?.name && (
          <text x={LEFT} y={TOP - 4}>
            {props.y.name}
          </text>
        )}
      </svg>
    </div>
  );
}

function shade(colours: string[], share: number): string {
  const index = Math.min(colours.length - 1, Math.max(0, Math.round(share * (colours.length - 1))));
  return colours[index] ?? "transparent";
}

/** A matrix of values; a year of day squares is `CalendarHeatmap`. */
export function Heatmap(props: {
  rows: string[];
  columns: string[];
  values: number[][];
  max?: number;
}): ReactNode {
  const theme = useCanvasTheme();
  const most = props.max ?? largest(1, props.values.flat());
  return (
    <div className="ac-card ac-table-wrap" {...placed(props)}>
      <table className="ac-table" style={{ borderCollapse: "separate", borderSpacing: 2 }}>
        <thead>
          <tr>
            <th />
            {props.columns.map((column) => (
              <th key={column}>{column}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {props.rows.map((row, rowIndex) => (
            <tr key={row}>
              <th>{row}</th>
              {props.columns.map((column, columnIndex) => {
                const value = props.values[rowIndex]?.[columnIndex] ?? 0;
                return (
                  <td
                    key={column}
                    title={`${row}, ${column}: ${plain(value)}`}
                    style={{
                      background: shade(theme.dataviz.sequential, value / most),
                      borderRadius: 2,
                      minWidth: 24,
                      height: 24,
                    }}
                  />
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export interface CalendarDay {
  date: string;
  value: number;
}

const DAY = 86_400_000;
const dayOf = (date: string): number => Date.parse(`${date}T00:00:00Z`);

/** Day squares a week to a column; pass `from` and `to` to draw a whole year. */
export function CalendarHeatmap(props: {
  days: CalendarDay[];
  from?: string;
  to?: string;
  max?: number;
  note?: string;
}): ReactNode {
  const theme = useCanvasTheme();
  const values = new Map(props.days.map((day) => [day.date, day.value]));
  const dates = props.days.map((day) => dayOf(day.date)).filter((at) => !Number.isNaN(at));
  const first = props.from ? dayOf(props.from) : smallest(Infinity, dates);
  const last = props.to ? dayOf(props.to) : largest(-Infinity, dates);
  const most =
    props.max ??
    largest(
      1,
      props.days.map((day) => day.value),
    );
  const start = first - new Date(first).getUTCDay() * DAY;
  const cells: ReactNode[] = [];
  if (Number.isFinite(first) && Number.isFinite(last)) {
    for (let at = start; at <= last; at += DAY) {
      const index = Math.round((at - start) / DAY);
      const date = new Date(at).toISOString().slice(0, 10);
      const value = values.get(date) ?? 0;
      cells.push(
        <rect
          key={date}
          x={Math.floor(index / 7) * 13}
          y={(index % 7) * 13}
          width={11}
          height={11}
          rx={2}
          fill={
            at < first
              ? "transparent"
              : value
                ? shade(theme.dataviz.sequential, value / most)
                : theme.bg.subtle
          }
        >
          <title>{`${date}: ${plain(value)}`}</title>
        </rect>,
      );
    }
  }
  const weeks = Math.ceil(cells.length / 7);
  return (
    <div className="ac-card" {...placed(props)}>
      <svg
        width="100%"
        viewBox={`0 0 ${Math.max(1, weeks * 13)} ${7 * 13}`}
        role="img"
        aria-label="Calendar heatmap"
      >
        {cells}
      </svg>
      {props.note && <div className="ac-meta">{props.note}</div>}
    </div>
  );
}
