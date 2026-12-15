// Native SVG donut chart with centered tabular KPI and right-hand legend rows.
import { cn } from "../../lib/utils";

export type DonutTone = "grow" | "save" | "ink" | "muted";

export interface DonutSegment {
  readonly label: string;
  readonly value: string;
  readonly share: number;
  readonly tone: DonutTone;
}

export interface DonutChartProps {
  title: string;
  badge?: string;
  centerValue: string;
  centerLabel: string;
  segments: readonly DonutSegment[];
  className?: string;
}

const SIZE = 140;
const CENTER = SIZE / 2;
const RADIUS = 52;
const STROKE = 14;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;

const STROKE_TOKEN: Record<DonutTone, string> = {
  grow: "var(--color-grow)",
  save: "var(--color-save)",
  ink: "var(--color-ink)",
  muted: "var(--color-ink-3)",
};

const DOT_CLASS: Record<DonutTone, string> = {
  grow: "bg-grow",
  save: "bg-save",
  ink: "bg-ink",
  muted: "bg-ink-3",
};

interface ComputedArc {
  readonly segment: DonutSegment;
  readonly dash: number;
  readonly offset: number;
  readonly percentText: string;
}

function buildArcs(segments: readonly DonutSegment[]): ComputedArc[] {
  const cleanShares = segments.map((seg) =>
    Number.isFinite(seg.share) && seg.share > 0 ? seg.share : 0,
  );
  const total = cleanShares.reduce((sum, n) => sum + n, 0);
  const denom = Math.max(total, 1);
  let cursor = 0;

  return segments.map((segment, index) => {
    const raw = cleanShares[index] ?? 0;
    const fraction = Math.max(0, Math.min(1, raw / denom));
    const dash = fraction * CIRCUMFERENCE;
    const offset = cursor;
    cursor += dash;
    const pct = total > 1 ? (raw / total) * 100 : raw * 100;
    return {
      segment,
      dash,
      offset,
      percentText: `${Math.round(pct)}%`,
    };
  });
}

export function DonutChart({
  title,
  badge,
  centerValue,
  centerLabel,
  segments,
  className,
}: DonutChartProps) {
  const arcs = buildArcs(segments);

  return (
    <section
      aria-label={title}
      data-chart="donut"
      className={cn("rounded-sheet bg-paper-2 p-5 shadow-(--shadow-card)", className)}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="m-0 text-title font-medium text-ink">{title}</h3>
        {badge && (
          <span className="rounded-full bg-paper-3 px-2.5 py-0.5 text-faint font-medium text-ink-2">
            {badge}
          </span>
        )}
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-6">
        <div className="relative flex size-[140px] flex-none items-center justify-center">
          <svg
            width={SIZE}
            height={SIZE}
            viewBox={`0 0 ${SIZE} ${SIZE}`}
            role="img"
            aria-label={`${title}: ${centerValue} ${centerLabel}`}
            className="block"
          >
            <circle
              cx={CENTER}
              cy={CENTER}
              r={RADIUS}
              fill="none"
              stroke="var(--color-paper-3)"
              strokeWidth={STROKE}
            />
            {arcs.map((arc) =>
              arc.dash > 0 ? (
                <circle
                  key={arc.segment.label}
                  data-donut-segment={arc.segment.label}
                  data-tone={arc.segment.tone}
                  cx={CENTER}
                  cy={CENTER}
                  r={RADIUS}
                  fill="none"
                  stroke={STROKE_TOKEN[arc.segment.tone]}
                  strokeWidth={STROKE}
                  strokeDasharray={`${arc.dash.toFixed(2)} ${CIRCUMFERENCE.toFixed(2)}`}
                  strokeDashoffset={(-arc.offset).toFixed(2)}
                  transform={`rotate(-90 ${CENTER} ${CENTER})`}
                />
              ) : null,
            )}
          </svg>
          <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center px-4 text-center">
            <span
              data-donut-center-value=""
              className="text-title font-medium text-ink tabular-nums"
            >
              {centerValue}
            </span>
            <span className="mt-0.5 text-label text-ink-3">{centerLabel}</span>
          </div>
        </div>

        <ul
          role="list"
          aria-label={`${title} breakdown`}
          className="m-0 flex min-w-44 flex-1 list-none flex-col gap-2.5 p-0"
        >
          {arcs.map(({ segment, percentText }) => (
            <li
              key={segment.label}
              data-donut-legend={segment.label}
              className="flex items-center justify-between gap-3"
            >
              <span className="flex min-w-0 items-center gap-2 text-body text-ink-2">
                <span
                  aria-hidden="true"
                  className={cn(
                    "inline-block size-[7px] flex-none rounded-full",
                    DOT_CLASS[segment.tone],
                  )}
                />
                <span className="truncate">{segment.label}</span>
              </span>
              <span className="flex flex-none items-baseline gap-2.5">
                <span className="text-body font-medium text-ink tabular-nums">{segment.value}</span>
                <span className="min-w-9 text-right text-meta text-ink-3 tabular-nums">
                  {percentText}
                </span>
              </span>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
