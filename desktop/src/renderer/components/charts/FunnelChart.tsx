// Horizontal rounded-bar funnel chart using Atlas paper/ink and book tokens.
import { cn } from "../../lib/utils";

export type FunnelTone = "grow" | "save" | "ink";

export interface FunnelStage {
  readonly label: string;
  readonly value: string;
  readonly share: string;
  readonly ratio: number;
  readonly tone?: FunnelTone;
}

export interface FunnelChartProps {
  title: string;
  meta?: string;
  stages: readonly FunnelStage[];
  className?: string;
}

const BAR_TONE: Record<FunnelTone, string> = {
  grow: "bg-grow",
  save: "bg-save",
  ink: "bg-ink",
};

const DOT_TONE: Record<FunnelTone, string> = {
  grow: "bg-grow",
  save: "bg-save",
  ink: "bg-ink",
};

function clampPercent(ratio: number): number {
  if (!Number.isFinite(ratio)) return 0;
  return Math.max(0, Math.min(1, ratio)) * 100;
}

export function FunnelChart({ title, meta, stages, className }: FunnelChartProps) {
  return (
    <section
      aria-label={title}
      data-chart="funnel"
      className={cn("rounded-sheet bg-paper-2 p-5 shadow-(--shadow-card)", className)}
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="m-0 text-title font-medium text-ink">{title}</h3>
        {meta && <span className="text-meta text-ink-3">{meta}</span>}
      </div>

      {stages.length === 0 ? (
        <p className="mt-4 mb-0 text-meta text-ink-3">No stages to show yet.</p>
      ) : (
        <ul
          role="list"
          aria-label={`${title} stages`}
          className="mt-4 mb-0 flex list-none flex-col gap-3 p-0"
        >
          {stages.map((stage) => {
            const tone: FunnelTone = stage.tone ?? "ink";
            const pct = clampPercent(stage.ratio);
            return (
              <li
                key={stage.label}
                data-funnel-stage={stage.label}
                data-tone={tone}
                className="flex flex-col gap-1.5"
              >
                <div className="flex items-baseline justify-between gap-3">
                  <span className="flex min-w-0 items-center gap-2 text-body text-ink-2">
                    <span
                      aria-hidden="true"
                      className={cn(
                        "inline-block size-[7px] flex-none rounded-full",
                        DOT_TONE[tone],
                      )}
                    />
                    <span className="truncate">{stage.label}</span>
                  </span>
                  <span className="flex flex-none items-baseline gap-2.5">
                    <span className="text-body font-medium text-ink tabular-nums">
                      {stage.value}
                    </span>
                    <span className="min-w-10 text-right text-meta text-ink-3 tabular-nums">
                      {stage.share}
                    </span>
                  </span>
                </div>
                <div className="h-2.5 w-full overflow-hidden rounded-full bg-paper-3">
                  <div
                    data-funnel-bar=""
                    className={cn("h-full rounded-full transition-all", BAR_TONE[tone])}
                    style={{ width: `${Number(pct.toFixed(2))}%` }}
                  />
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
