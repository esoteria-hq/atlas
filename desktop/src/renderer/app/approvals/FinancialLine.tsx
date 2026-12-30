// A researched figure (the financial engine's) read as a figure's line is designed (a receipt's; a
// card shows the figure as its tag, a label; how it was worked out is under the card's Details,
// FigureSource.tsx): the amount, its book and what the money is for ("$14,000 to earn ·
// Contoso's Q1 expansion"), How? opening how it was worked out, where its numbers came from, what
// it assumes, when it counts, how sure Atlas is and its history.
// With no figure Atlas can stand behind, the line is Answer, grey and alone
// (docs/adr/2026-10-18-grow-and-save-show-only-beside-a-figure.md).
import { type ReactNode, useRef, useState } from "react";
import type { FinancialView } from "../../../contract/generated";
import { preciseMoney } from "../../../shared/money";
import { BookMark } from "../../components/book-mark";
import { bookWord } from "../../lib/words";
import { FinancialHistory } from "./FinancialHistory";
import { FoldLayer } from "../../components/open-layer";
import { PRESS_ROOM } from "../../components/ui/press-room";
import { cn } from "../../lib/utils";

export const hasFigure = (value: FinancialView): boolean =>
  value.eligible &&
  (value.category === "grow" || value.category === "save") &&
  value.amount_cents !== null &&
  value.amount_cents !== 0 &&
  !!value.currency;

export const financialAmount = (value: FinancialView): string =>
  `${preciseMoney(value.amount_cents ?? 0, value.currency ?? "USD")}${
    value.cadence && value.cadence !== "once" ? `/${value.cadence}` : ""
  }`;

/** What of a figure has come true, less what was taken back, and whether that is all of it. */
export function cameTrue(value: FinancialView): { cents: number; all: boolean } {
  const cents = (value.history ?? []).reduce((sum, entry) => sum + entry.amount_cents, 0);
  return {
    cents,
    all: cents > 0 && (value.remaining_cents === 0 || cents >= (value.amount_cents ?? 0)),
  };
}

/** `done`: the figure is what came true, however much more there may be. */
export function FinancialLine({ value, done }: { value: FinancialView; done?: boolean }) {
  const [open, setOpen] = useState(false);
  const how = useRef<HTMLButtonElement>(null);
  const book = value.category === "grow" || value.category === "save" ? value.category : null;
  if (!hasFigure(value) || !book) return <AnswerLine />;
  const why = value.assessment;
  return (
    <div className="flex flex-col gap-1.5 rounded-[10px] bg-paper px-3 py-2 text-meta">
      <p className="m-0 flex flex-wrap items-center gap-x-2 gap-y-0.5">
        <span className="inline-flex items-center gap-1.5 text-row leading-[1.55] font-medium text-ink">
          <BookMark book={book} />
          {financialAmount(value)}
        </span>
        <span className="font-medium text-ink-2">
          {bookWord(book, done ?? cameTrue(value).all)}
        </span>
        {why?.goal && <span className="text-ink-3">· {why.goal}</span>}
        {why && (
          <button
            ref={how}
            type="button"
            aria-expanded={open}
            onClick={() => setOpen(!open)}
            className={cn(
              PRESS_ROOM,
              "ml-auto rounded-[6px] px-1 text-ink-3 underline decoration-hair underline-offset-[3px] transition-colors hover:text-ink",
            )}
          >
            {open ? "Hide" : "How?"}
          </button>
        )}
        {open && <FoldLayer onClose={() => setOpen(false)} back={how} />}
      </p>
      {open && <FinancialHow value={value} />}
    </div>
  );
}

/** How the researched figure was worked out, where its numbers came from, what it assumes, when
 * it counts, how sure Atlas is, and its history. */
export function FinancialHow({ value }: { value: FinancialView }) {
  const why = value.assessment;
  return (
    <dl className="m-0 grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-0.5 border-t border-hair-2 pt-1.5 first:border-t-0 first:pt-0">
      <Row label={hasFigure(value) ? "Worked out" : "Why no figure"} words={why?.calculation} />
      <Row label="From" words={why?.sources.join(" · ")} />
      <Row label="Assumes" words={why ? assumed(why.assumptions) : undefined} />
      <Row label="Counts when" words={why?.success_condition} />
      <Row label="How sure" words={why?.uncertainty} />
      {!!value.history?.length && (
        <Row label="History">
          <FinancialHistory entries={value.history} />
        </Row>
      )}
      <Row label="Not checked" words={value.error ?? undefined} />
    </dl>
  );
}

const assumed = (assumptions: readonly string[]): string =>
  assumptions
    .map((each) => each.trim())
    .filter(Boolean)
    .map((each, at, all) => (at < all.length - 1 && !/[.!?]$/.test(each) ? `${each};` : each))
    .join(" ");

function Row({
  label,
  words,
  children,
}: {
  label: string;
  words?: string | undefined;
  children?: ReactNode;
}) {
  if (!children && !words?.trim()) return null;
  return (
    <>
      <dt className="text-ink-3">{label}</dt>
      <dd className="m-0 min-w-0 text-ink-2 [overflow-wrap:anywhere]">{children ?? words}</dd>
    </>
  );
}

/** Answer, grey and alone (docs/adr/2026-10-18-grow-and-save-show-only-beside-a-figure.md). */
export function AnswerLine() {
  return (
    <div className="text-meta">
      <p className="m-0 font-medium text-answer">Answer</p>
    </div>
  );
}
