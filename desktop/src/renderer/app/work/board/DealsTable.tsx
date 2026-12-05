// Sales' Deals as a table (spec story 20): the deal (its company, and the person on it the user was
// last in touch with), its stage as a pill with its close date under it, its value in its own
// currency, and its last touch. A deal gone quiet says so in the pill, in warn, its stage moving to
// the line under it. Each row is one `button`, a stop of the page's roving grid; the head is for
// the eye, since each row's label and description say every column.
import { cn } from "../../../lib/utils";
import { ROVING_ROW } from "../../../components/use-roving-list";
import { dayOf, fmtAmount, stageWord } from "../../rolodex";
import type { DealRow } from "./board-data";
import { DEALS } from "./board-words";

const COLUMNS =
  "grid grid-cols-[minmax(0,1.7fr)_minmax(0,1fr)_104px_112px] items-center gap-4 px-[18px]";

export function DealsHead() {
  return (
    <div
      aria-hidden="true"
      className={cn(COLUMNS, "min-h-[38px] text-faint font-semibold text-ink-3")}
    >
      <span>{DEALS.deal}</span>
      <span>{DEALS.stage}</span>
      <span>{DEALS.value}</span>
      <span className="text-right">{DEALS.lastTouch}</span>
    </div>
  );
}

/** The user's day at `now`, as a top block writes a day (YYYY-MM-DD). */
function dayAt(now: number): string {
  const at = new Date(now);
  const two = (n: number) => String(n).padStart(2, "0");
  return `${at.getFullYear()}-${two(at.getMonth() + 1)}-${two(at.getDate())}`;
}

/** When it is due to close, in words ("Closes Dec 20", "Closes today"); null for no close date. */
function closeWords(close: string | null, now: number): string | null {
  if (!close) return null;
  const label = dayOf(close, now);
  const day = label === "Today" || label === "Yesterday" ? label.toLowerCase() : label;
  return close < dayAt(now) ? DEALS.closed(day) : DEALS.closes(day);
}

export function DealLine({ row, now, onOpen }: { row: DealRow; now: number; onOpen: () => void }) {
  const { deal, entry, quiet } = row;
  const company = entry.company_name ?? entry.name;
  const stage = stageWord(deal.stage);
  const close = closeWords(deal.close, now);
  const value = fmtAmount(deal.amount, deal.currency);
  const touch =
    quiet !== null
      ? DEALS.daysAgo(quiet)
      : deal.last_touch
        ? dayOf(deal.last_touch, now)
        : DEALS.never;
  const under = [quiet !== null ? stage : null, close].filter(Boolean).join(" · ");
  return (
    <li className="border-t border-hair-2 first:border-t-0">
      <button
        type="button"
        data-raw="row"
        {...ROVING_ROW}
        aria-label={`${company}, ${entry.name}`}
        aria-description={[
          quiet !== null ? DEALS.quiet : null,
          stage,
          close,
          value,
          `${DEALS.lastTouch} ${touch}`,
        ]
          .filter(Boolean)
          .join(", ")}
        onClick={onOpen}
        className={cn(
          COLUMNS,
          "min-h-14 w-full py-2 text-left text-body text-ink-2 hover:bg-paper",
        )}
      >
        <span className="flex min-w-0 flex-col">
          <span className="truncate font-semibold text-ink">{company}</span>
          <span className="truncate text-meta text-ink-3">{entry.name}</span>
        </span>
        <span className="flex min-w-0 flex-col items-start gap-1">
          <span
            data-deal-quiet={quiet !== null || undefined}
            className={cn(
              "rounded-md px-2 py-0.5 text-faint font-semibold whitespace-nowrap",
              quiet !== null ? "bg-warn-soft text-warn" : "bg-paper-3 text-ink-2",
            )}
          >
            {quiet !== null ? DEALS.quiet : stage}
          </span>
          {under && <span className="truncate text-faint text-ink-3">{under}</span>}
        </span>
        <span className="font-semibold text-ink tabular-nums">{value}</span>
        <span className="text-right text-meta text-ink-3">{touch}</span>
      </button>
    </li>
  );
}
