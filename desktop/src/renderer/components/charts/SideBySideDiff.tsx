// Two-column diff comparison linking Save-accented cards with SVG horizontal connectors.
import { cn } from "../../lib/utils";

export interface SideBySideDiffRow {
  readonly leftLabel: string;
  readonly leftAmount: string;
  readonly rightLabel: string;
  readonly rightAmount: string;
}

export interface SideBySideDiffProps {
  title: string;
  badge?: string;
  leftTitle: string;
  leftTotal: string;
  rightTitle: string;
  rightTotal: string;
  rows: readonly SideBySideDiffRow[];
  footer?: string;
  className?: string;
}

export function SideBySideDiff({
  title,
  badge,
  leftTitle,
  leftTotal,
  rightTitle,
  rightTotal,
  rows,
  footer,
  className,
}: SideBySideDiffProps) {
  return (
    <section
      aria-label={title}
      data-chart="side-by-side-diff"
      className={cn("rounded-sheet bg-paper-2 p-5 shadow-(--shadow-card)", className)}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="m-0 text-title font-medium text-ink">{title}</h3>
        {badge && (
          <span className="inline-flex items-center gap-1.5 rounded-full bg-save-soft px-2.5 py-0.5 text-faint font-medium text-ink">
            <span aria-hidden="true" className="inline-block size-[7px] rounded-full bg-save" />
            <span>{badge}</span>
          </span>
        )}
      </div>

      <div className="mt-4 grid grid-cols-[minmax(0,1fr)_48px_minmax(0,1fr)] items-end gap-0">
        <div className="flex min-w-0 items-baseline justify-between gap-2 px-1">
          <span className="truncate text-meta text-ink-3">{leftTitle}</span>
          <span className="flex-none text-title font-medium text-ink tabular-nums">
            {leftTotal}
          </span>
        </div>
        <div aria-hidden="true" />
        <div className="flex min-w-0 items-baseline justify-between gap-2 px-1">
          <span className="flex min-w-0 items-center gap-1.5 text-meta text-ink-3">
            <span
              aria-hidden="true"
              className="inline-block size-[7px] flex-none rounded-full bg-save"
            />
            <span className="truncate">{rightTitle}</span>
          </span>
          <span className="flex-none text-title font-medium text-ink tabular-nums">
            {rightTotal}
          </span>
        </div>
      </div>

      <ul
        role="list"
        aria-label={`${title} rows`}
        className="mt-3 mb-0 flex list-none flex-col gap-2.5 p-0"
      >
        {rows.map((row) => (
          <li
            key={`${row.leftLabel}-${row.rightLabel}`}
            data-diff-row=""
            className="grid grid-cols-[minmax(0,1fr)_48px_minmax(0,1fr)] items-center"
          >
            <div className="relative flex min-w-0 items-baseline justify-between gap-3 overflow-hidden rounded-paper bg-paper py-2.5 pr-3.5 pl-4 shadow-(--shadow-line)">
              <span aria-hidden="true" className="absolute inset-y-0 left-0 w-[3px] bg-save-line" />
              <span className="truncate text-body text-ink-2">{row.leftLabel}</span>
              <span className="flex-none text-body font-medium text-ink tabular-nums">
                {row.leftAmount}
              </span>
            </div>

            <div className="flex items-center justify-center">
              <svg
                width={48}
                height={16}
                viewBox="0 0 48 16"
                aria-hidden="true"
                data-diff-connector=""
                className="block flex-none"
              >
                <circle cx={6} cy={8} r={3} fill="var(--color-save)" />
                <line x1={9} y1={8} x2={39} y2={8} stroke="var(--color-save)" strokeWidth={1.5} />
                <circle cx={42} cy={8} r={3} fill="var(--color-save)" />
              </svg>
            </div>

            <div className="relative flex min-w-0 items-baseline justify-between gap-3 overflow-hidden rounded-paper bg-save-soft py-2.5 pr-3.5 pl-4 shadow-(--shadow-line)">
              <span aria-hidden="true" className="absolute inset-y-0 left-0 w-[3px] bg-save" />
              <span className="truncate text-body text-ink">{row.rightLabel}</span>
              <span className="flex-none text-body font-medium text-ink tabular-nums">
                {row.rightAmount}
              </span>
            </div>
          </li>
        ))}
      </ul>

      {footer && (
        <p className="mt-4 mb-0 border-t border-hair-2 pt-3 text-meta text-ink-3">{footer}</p>
      )}
    </section>
  );
}
