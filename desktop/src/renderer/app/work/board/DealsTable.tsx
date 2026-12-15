// Sales' Deals as a table (spec story 20): the deal (its company, and the person on it the user was
// last in touch with), its stage as a pill with its close date under it, its value in its own
// currency, and its last touch. A deal gone quiet says so in the pill, in warn, its stage moving to
// the line under it. Each row is one `button`, a stop of the page's roving grid; the head is for
// the eye, since each row's label and description say every column.
import type { HygieneKind, SalesDealHygiene } from "../../../../contract/generated";
import { cn } from "../../../lib/utils";
import { ROVING_ROW } from "../../../components/use-roving-list";
import { dayKeyIn, inSentence } from "../../../lib/time";
import { dayOf, fmtAmount, stageWord } from "../../rolodex";
import type { DealRow } from "./board-data";
import { DEALS } from "./board-words";

const COLUMNS =
  "grid grid-cols-[minmax(0,1.7fr)_minmax(0,1fr)_104px_112px] items-center gap-4 px-[18px]";

const PILL = "rounded-md px-2 py-0.5 text-faint font-medium whitespace-nowrap";
const WARN_PILL = "bg-warn-soft text-warn";
const STAGE_TIERS = [1, 2, 3, 4] as const;

const EXTRA_HYGIENE: readonly {
  kind: Exclude<HygieneKind, "gone_quiet">;
  label: string;
  tone: string;
}[] = [
  { kind: "past_due", label: "Past due", tone: WARN_PILL },
  {
    kind: "no_next_step",
    label: "No next step",
    tone: "border border-save-line bg-save-soft text-ink-2",
  },
  { kind: "no_amount", label: "No amount", tone: "bg-paper-3 text-ink-3" },
];

export function DealsHead() {
  return (
    <div
      aria-hidden="true"
      className={cn(COLUMNS, "min-h-[38px] text-faint font-medium text-ink-3")}
    >
      <span>{DEALS.deal}</span>
      <span>{DEALS.stage}</span>
      <span>{DEALS.value}</span>
      <span className="text-right">{DEALS.lastTouch}</span>
    </div>
  );
}

/** When it is due to close, on the user's calendar, in words ("Closes Dec 20", "Closes today");
 * null for no close date. */
function closeWords(close: string | null, now: number, zone: string | undefined): string | null {
  if (!close) return null;
  const day = inSentence(dayOf(close, now, zone));
  return close < dayKeyIn(now, zone) ? DEALS.closed(day) : DEALS.closes(day);
}

export function DealLine({
  row,
  now,
  zone,
  onOpen,
  hygiene,
}: {
  row: DealRow;
  now: number;
  zone: string | undefined;
  onOpen: () => void;
  hygiene?: SalesDealHygiene | undefined;
}) {
  const { deal, entry, quiet } = row;
  const company = entry.company_name ?? entry.name;
  const stage = stageWord(deal.stage);
  const close = closeWords(deal.close, now, zone);
  const value = fmtAmount(deal.amount, deal.currency);
  const flags = hygiene?.flags ?? [];
  const isQuiet = quiet !== null || flags.includes("gone_quiet");
  const hasAttention = isQuiet || flags.includes("past_due");
  const extraPills = hygiene ? EXTRA_HYGIENE.filter((item) => flags.includes(item.kind)) : [];
  const dashTone = hasAttention
    ? "bg-save"
    : hygiene && hygiene.stage_tier >= 2
      ? "bg-grow"
      : "bg-ink-3";
  const touch =
    quiet !== null
      ? DEALS.daysAgo(quiet)
      : deal.last_touch
        ? dayOf(deal.last_touch, now, zone)
        : DEALS.never;
  const under = [isQuiet ? stage : null, close].filter(Boolean).join(" · ");
  return (
    <li className="border-t border-hair-2 first:border-t-0">
      <button
        type="button"
        data-raw="row"
        {...ROVING_ROW}
        aria-label={`${company}, ${entry.name}`}
        aria-description={[
          isQuiet ? DEALS.quiet : null,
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
          <span className="truncate font-medium text-ink">{company}</span>
          <span className="truncate text-meta text-ink-3">{entry.name}</span>
        </span>
        <span className="flex min-w-0 flex-col items-start gap-1">
          {hygiene && (
            <span
              aria-hidden="true"
              data-stage-tier={hygiene.stage_tier}
              className="flex items-center gap-1"
            >
              {STAGE_TIERS.map((step) => (
                <span
                  key={step}
                  data-stage-dash={step <= hygiene.stage_tier ? "filled" : "empty"}
                  className={cn(
                    "h-[3px] w-3 rounded-full",
                    step <= hygiene.stage_tier ? dashTone : "bg-paper-3",
                  )}
                />
              ))}
            </span>
          )}
          <span className="flex flex-wrap items-center gap-1">
            <span
              data-deal-quiet={isQuiet || undefined}
              className={cn(PILL, isQuiet ? WARN_PILL : "bg-paper-3 text-ink-2")}
            >
              {isQuiet ? DEALS.quiet : stage}
            </span>
            {extraPills.map((pill) => (
              <span key={pill.kind} data-deal-hygiene={pill.kind} className={cn(PILL, pill.tone)}>
                {pill.label}
              </span>
            ))}
          </span>
          {under && <span className="truncate text-faint text-ink-3">{under}</span>}
        </span>
        <span className="font-medium text-ink tabular-nums">{value}</span>
        <span className="text-right text-meta text-ink-3">{touch}</span>
      </button>
    </li>
  );
}
