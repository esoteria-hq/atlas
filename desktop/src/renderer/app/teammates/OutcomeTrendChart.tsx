// Accessible ink-on-paper trend charts for Teammate Outcomes: percent progress bar, discrete bar
// chart, and continuous sparkline with dashed target line.
import type { TeammateOutcomeReadingView } from "../../../contract/generated";
import { chooseChartMode } from "./outcome-format";

export function OutcomeTrendChart({
  metricName,
  unit,
  baseline,
  latest,
  target,
  readings,
}: {
  metricName: string;
  unit: string;
  baseline: number | null;
  latest: number | null;
  target: number | null;
  readings: readonly TeammateOutcomeReadingView[];
}) {
  const mode = chooseChartMode(unit, readings);

  if (mode === "percent") {
    const current = latest ?? baseline;
    const clamped = (v: number) => Math.max(0, Math.min(100, v));
    const currentPct = current !== null ? clamped(current) : null;
    const baselinePct = baseline !== null ? clamped(baseline) : null;
    const targetPct = target !== null ? clamped(target) : null;
    return (
      <div
        role="img"
        aria-label={`${metricName} progress bar`}
        data-outcome-chart="percent"
        className="flex flex-col gap-1.5"
      >
        <div className="relative h-2.5 w-full overflow-hidden rounded-full bg-paper-3">
          {currentPct !== null && (
            <div className="h-full rounded-full bg-ink" style={{ width: `${currentPct}%` }} />
          )}
          {baselinePct !== null && (
            <span
              aria-hidden="true"
              className="absolute inset-y-0 w-0.5 bg-ink-3"
              style={{ left: `${baselinePct}%` }}
            />
          )}
          {targetPct !== null && (
            <span
              aria-hidden="true"
              className="absolute inset-y-0 w-0.5 bg-ink"
              style={{ left: `calc(${targetPct}% - 1px)` }}
            />
          )}
        </div>
        {current === null && <span className="text-faint text-ink-3">Measuring baseline…</span>}
      </div>
    );
  }

  if (readings.length < 2) {
    return (
      <p data-outcome-chart="empty" className="m-0 text-faint text-ink-3">
        {baseline !== null || readings.length === 1 ? "Baseline measured" : "Measuring baseline…"}
      </p>
    );
  }

  const width = 280;
  const height = 72;
  const padX = 8;
  const padY = 10;
  const plotW = width - padX * 2;
  const plotH = height - padY * 2;

  const allValues = readings.map((r) => r.value);
  if (target !== null) allValues.push(target);
  if (baseline !== null) allValues.push(baseline);
  let minVal = Math.min(...allValues);
  let maxVal = Math.max(...allValues);
  if (mode === "bar" && minVal > 0) minVal = 0;
  if (maxVal === minVal) {
    maxVal = minVal + 1;
  }
  const yOf = (val: number) => padY + plotH - ((val - minVal) / (maxVal - minVal)) * plotH;
  const targetY = target !== null ? yOf(target) : null;

  if (mode === "bar") {
    const gap = 4;
    const barW = Math.max(4, (plotW - gap * (readings.length - 1)) / readings.length);
    return (
      <svg
        role="img"
        aria-label={`${metricName} trend chart`}
        data-outcome-chart="bar"
        viewBox={`0 0 ${width} ${height}`}
        className="h-[72px] w-full text-ink"
      >
        <line
          x1={padX}
          y1={height - padY}
          x2={width - padX}
          y2={height - padY}
          stroke="currentColor"
          strokeOpacity={0.14}
          strokeWidth={1}
        />
        {targetY !== null && (
          <line
            x1={padX}
            y1={targetY}
            x2={width - padX}
            y2={targetY}
            stroke="currentColor"
            strokeOpacity={0.4}
            strokeWidth={1}
            strokeDasharray="3 3"
          />
        )}
        {readings.map((reading, index) => {
          const x = padX + index * (barW + gap);
          const y = yOf(reading.value);
          const h = Math.max(2, height - padY - y);
          const isLast = index === readings.length - 1;
          return (
            <rect
              key={reading.id}
              x={x}
              y={y}
              width={barW}
              height={h}
              rx={2}
              fill="currentColor"
              fillOpacity={isLast ? 0.92 : 0.35}
            />
          );
        })}
      </svg>
    );
  }

  const stepX = plotW / Math.max(1, readings.length - 1);
  const points = readings.map((reading, index) => ({
    id: reading.id,
    x: padX + index * stepX,
    y: yOf(reading.value),
  }));
  const poly = points.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");

  return (
    <svg
      role="img"
      aria-label={`${metricName} trend chart`}
      data-outcome-chart="line"
      viewBox={`0 0 ${width} ${height}`}
      className="h-[72px] w-full text-ink"
    >
      <line
        x1={padX}
        y1={height - padY}
        x2={width - padX}
        y2={height - padY}
        stroke="currentColor"
        strokeOpacity={0.14}
        strokeWidth={1}
      />
      {targetY !== null && (
        <line
          x1={padX}
          y1={targetY}
          x2={width - padX}
          y2={targetY}
          stroke="currentColor"
          strokeOpacity={0.4}
          strokeWidth={1}
          strokeDasharray="3 3"
        />
      )}
      <polyline
        fill="none"
        stroke="currentColor"
        strokeWidth={2}
        strokeLinecap="round"
        strokeLinejoin="round"
        points={poly}
      />
      {points.map((pt, index) => (
        <circle
          key={pt.id}
          cx={pt.x}
          cy={pt.y}
          r={index === points.length - 1 ? 3.5 : 2.25}
          fill="currentColor"
        />
      ))}
    </svg>
  );
}
