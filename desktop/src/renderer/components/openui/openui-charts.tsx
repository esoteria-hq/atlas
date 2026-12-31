// Monochrome ink-on-paper SVG charts for Atlas OpenUI inline visuals.
import { cn } from "../../lib/utils";

export interface ChartSeries {
  name: string;
  values: number[];
}

function formatNumber(value: number, unit?: string): string {
  const rounded = Number.isInteger(value) ? String(value) : value.toFixed(1).replace(/\.0$/, "");
  return unit ? `${rounded}${unit}` : rounded;
}

const LINE_STYLES = [
  { stroke: "stroke-ink", width: 1.7, dash: undefined },
  { stroke: "stroke-ink-3", width: 1.4, dash: "4 3" },
  { stroke: "stroke-ink-4", width: 1.3, dash: "2 3" },
] as const;

const BAR_STYLES = ["bg-ink", "bg-ink-3", "bg-ink-4"] as const;

export function OpenUiLineChart({
  labels,
  series,
  unit,
  note,
}: {
  labels: readonly string[];
  series: readonly ChartSeries[];
  unit?: string | undefined;
  note?: string | undefined;
}) {
  const safeSeries = series.filter((s) => s.values.length > 0).slice(0, 3);
  if (safeSeries.length === 0) return null;

  const pointCount = Math.max(labels.length, ...safeSeries.map((s) => s.values.length));
  if (pointCount === 0) return null;

  const allValues = safeSeries.flatMap((s) => s.values).filter((v) => Number.isFinite(v));
  if (allValues.length === 0) return null;

  const rawMin = Math.min(...allValues);
  const rawMax = Math.max(...allValues);
  const pad = rawMax === rawMin ? Math.max(Math.abs(rawMax) * 0.1, 1) : (rawMax - rawMin) * 0.14;
  const min = rawMin - pad;
  const max = rawMax + pad;
  const span = Math.max(max - min, 1);

  const width = 560;
  const padX = 24;
  const topY = 16;
  const baseY = 86;
  const plotH = baseY - topY;
  const xAt = (index: number) =>
    pointCount === 1 ? width / 2 : padX + (index * (width - padX * 2)) / (pointCount - 1);
  const yAt = (value: number) => baseY - ((value - min) / span) * plotH;

  const labelStep = Math.max(1, Math.ceil(labels.length / 6));

  return (
    <div className="flex flex-col gap-2">
      {(safeSeries.length > 1 || note || safeSeries[0]?.name) && (
        <div className="flex flex-wrap items-center justify-between gap-2 text-faint text-ink-3">
          <div className="flex flex-wrap items-center gap-3">
            {safeSeries.map((item, idx) => (
              <span key={`${item.name}-${idx}`} className="inline-flex items-center gap-1.5">
                <svg width="14" height="6" viewBox="0 0 14 6" aria-hidden="true">
                  <line
                    x1="0"
                    y1="3"
                    x2="14"
                    y2="3"
                    className={LINE_STYLES[idx]?.stroke ?? "stroke-ink"}
                    strokeWidth={LINE_STYLES[idx]?.width ?? 1.5}
                    strokeDasharray={LINE_STYLES[idx]?.dash}
                  />
                </svg>
                <span>{item.name}</span>
              </span>
            ))}
          </div>
          {note && <span>{note}</span>}
        </div>
      )}

      <svg
        viewBox={`0 0 ${width} 106`}
        className="block h-[106px] w-full overflow-visible"
        role="img"
        aria-label={safeSeries.map((s) => s.name).join(", ") || "Line chart"}
      >
        <line x1={padX} y1={topY} x2={width - padX} y2={topY} className="stroke-hair-2" />
        <line
          x1={padX}
          y1={topY + plotH / 2}
          x2={width - padX}
          y2={topY + plotH / 2}
          className="stroke-hair-2"
        />
        <line x1={padX} y1={baseY} x2={width - padX} y2={baseY} className="stroke-hair" />

        {safeSeries.map((item, seriesIdx) => {
          const style = LINE_STYLES[seriesIdx] ?? LINE_STYLES[0];
          const coords = item.values.map((v, i) => ({ x: xAt(i), y: yAt(v), v }));
          if (coords.length === 0) return null;
          const linePath = coords
            .map((pt, i) => `${i === 0 ? "M" : "L"} ${pt.x} ${pt.y}`)
            .join(" ");
          const firstPt = coords[0];
          const lastPt = coords.at(-1);
          const areaPath =
            seriesIdx === 0 && coords.length > 1 && firstPt && lastPt
              ? `${linePath} L ${lastPt.x} ${baseY} L ${firstPt.x} ${baseY} Z`
              : null;
          return (
            <g key={`${item.name}-${seriesIdx}`}>
              {areaPath && <path d={areaPath} className="fill-ink/[0.05]" />}
              {coords.length > 1 && (
                <path
                  d={linePath}
                  fill="none"
                  className={style.stroke}
                  strokeWidth={style.width}
                  strokeDasharray={style.dash}
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              )}
              {coords.map((pt, i) => {
                const isEdge = i === 0 || i === coords.length - 1;
                return (
                  <g key={i}>
                    <circle
                      cx={pt.x}
                      cy={pt.y}
                      r={isEdge ? 3 : 2.2}
                      className={seriesIdx === 0 ? "fill-ink" : "fill-ink-3"}
                    />
                    {seriesIdx === 0 && (isEdge || coords.length <= 6) && (
                      <text
                        x={pt.x}
                        y={pt.y - 8}
                        textAnchor={i === 0 ? "start" : i === coords.length - 1 ? "end" : "middle"}
                        className="fill-ink text-[10.5px] font-medium tabular-nums"
                      >
                        {formatNumber(pt.v, unit)}
                      </text>
                    )}
                  </g>
                );
              })}
            </g>
          );
        })}

        {labels.map((label, i) => {
          const isLast = i === labels.length - 1;
          if (!isLast && i % labelStep !== 0) return null;
          return (
            <text
              key={`${label}-${i}`}
              x={xAt(i)}
              y={101}
              textAnchor={i === 0 ? "start" : isLast ? "end" : "middle"}
              className="fill-ink-3 text-[10.5px]"
            >
              {label}
            </text>
          );
        })}
      </svg>
    </div>
  );
}

export function OpenUiBarChart({
  labels,
  series,
  unit,
  note,
}: {
  labels: readonly string[];
  series: readonly ChartSeries[];
  unit?: string | undefined;
  note?: string | undefined;
}) {
  const safeSeries = series.filter((s) => s.values.length > 0).slice(0, 3);
  if (safeSeries.length === 0 || labels.length === 0) return null;

  const allValues = safeSeries
    .flatMap((s) => s.values)
    .map((v) => (Number.isFinite(v) ? Math.max(0, v) : 0));
  const maxVal = Math.max(...allValues, 1);

  return (
    <div className="flex flex-col gap-2.5">
      {(safeSeries.length > 1 || note) && (
        <div className="flex flex-wrap items-center justify-between gap-2 text-faint text-ink-3">
          {safeSeries.length > 1 && (
            <div className="flex flex-wrap items-center gap-3">
              {safeSeries.map((item, idx) => (
                <span key={`${item.name}-${idx}`} className="inline-flex items-center gap-1.5">
                  <span
                    className={cn(
                      "inline-block h-2 w-2 rounded-[4px]",
                      BAR_STYLES[idx] ?? "bg-ink",
                    )}
                  />
                  <span>{item.name}</span>
                </span>
              ))}
            </div>
          )}
          {note && <span>{note}</span>}
        </div>
      )}

      <div className="flex flex-col gap-2.5">
        {labels.map((label, rowIdx) => {
          const vals = safeSeries.map((s) => s.values[rowIdx] ?? 0);
          return (
            <div key={`${label}-${rowIdx}`} className="flex flex-col gap-1">
              <div className="flex items-baseline justify-between gap-2 text-faint">
                <span className="text-ink-2">{label}</span>
                <span className="text-ink-3 tabular-nums">
                  {vals.map((v, idx) => (
                    <span key={idx}>
                      {idx > 0 ? " vs " : ""}
                      <span className={idx === 0 ? "font-medium text-ink" : undefined}>
                        {formatNumber(v, unit)}
                      </span>
                    </span>
                  ))}
                </span>
              </div>
              <div className="flex flex-col gap-1">
                {vals.map((v, idx) => {
                  const pct = Math.max(2, Math.min(100, (Math.max(0, v) / maxVal) * 100));
                  return (
                    <div key={idx} className="h-1.5 w-full overflow-hidden rounded-full bg-paper-3">
                      <div
                        className={cn("h-full rounded-full", BAR_STYLES[idx] ?? "bg-ink")}
                        style={{ width: `${pct}%` }}
                      />
                    </div>
                  );
                })}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
