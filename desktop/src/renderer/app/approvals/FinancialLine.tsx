// A researched figure as a receipt's line: amount, book, what it is for, and How? to its working.
import { type ReactNode, useRef, useState } from "react";
import type { FinancialView } from "../../../contract/generated";
import { preciseMoney } from "../../../shared/money";
import type { OwnFigure } from "../../api/own-figure";
import { BOOK, BookMark } from "../../components/book-mark";
import { FinancialHistory } from "./FinancialHistory";
import { FigureField } from "./WorthLine";
import { FoldLayer } from "../../components/open-layer";

export const hasFigure = (value: FinancialView): boolean =>
  value.eligible &&
  (value.category === "grow" || value.category === "save") &&
  value.amount_cents !== null &&
  !!value.currency;

export const financialAmount = (value: FinancialView): string =>
  `${preciseMoney(value.amount_cents ?? 0, value.currency ?? "USD")}${
    value.cadence && value.cadence !== "once" ? `/${value.cadence}` : ""
  }`;

export function FinancialLine({
  value,
  onSay,
}: {
  value: FinancialView;
  onSay?: (figure: OwnFigure) => void;
}) {
  const [open, setOpen] = useState(false);
  const how = useRef<HTMLButtonElement>(null);
  const book = value.category === "grow" || value.category === "save" ? value.category : null;
  if (!hasFigure(value) || !book) return <AnswerLine />;
  const why = value.assessment;
  return (
    <div className="flex flex-col gap-1.5 rounded-[10px] bg-paper px-3 py-2 text-meta">
      <p className="m-0 flex flex-wrap items-center gap-x-2 gap-y-0.5">
        <span className="inline-flex items-center gap-1.5 text-row leading-[1.55] font-medium text-ink tabular-nums">
          <BookMark book={book} />
          {financialAmount(value)}
        </span>
        <span className="font-medium text-ink-2">{BOOK[book].word}</span>
        {why?.goal && <span className="text-ink-3">· {why.goal}</span>}
        {(why || onSay) && (
          <button
            ref={how}
            type="button"
            aria-expanded={open}
            onClick={() => setOpen(!open)}
            className="ml-auto rounded-[6px] px-1 text-ink-3 underline decoration-hair underline-offset-[3px] transition-colors hover:text-ink"
          >
            {open ? "Hide" : "How?"}
          </button>
        )}
        {open && <FoldLayer onClose={() => setOpen(false)} back={how} />}
      </p>
      {open && <FinancialHow value={value} book={book} onSay={onSay} />}
    </div>
  );
}

export function FinancialHow({
  value,
  book,
  onSay,
}: {
  value: FinancialView;
  book: "grow" | "save";
  onSay?: (figure: OwnFigure) => void;
}) {
  const [typing, setTyping] = useState(false);
  const why = value.assessment;
  return (
    <>
      <dl className="m-0 grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-0.5 border-t border-hair-2 pt-1.5 first:border-t-0 first:pt-0">
        <Row label="Worked out" words={why?.calculation} />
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
        {onSay && (
          <Row label="Wrong?">
            <span className="flex flex-wrap items-center gap-x-1.5 gap-y-1 text-ink-2">
              <button
                data-raw="word"
                type="button"
                onClick={() => setTyping(true)}
                className="rounded-[6px] px-0.5 font-medium whitespace-nowrap text-ink transition-colors hover:bg-paper-2"
              >
                Set the right figure
              </button>
              <button
                type="button"
                onClick={() => onSay({ amount_cents: null })}
                className="ml-auto rounded-[6px] px-1 text-ink-3 underline decoration-hair underline-offset-[3px] transition-colors hover:text-ink"
              >
                Use researched figure
              </button>
            </span>
          </Row>
        )}
      </dl>
      {typing && onSay && (
        <FigureField
          worth={{
            usd: value.currency === "USD" ? (value.amount_cents ?? 0) / 100 : 0,
            book,
            basis: why?.goal ?? "",
            ...(value.currency === "USD"
              ? {}
              : {
                  other: {
                    amount: (value.amount_cents ?? 0) / 100,
                    currency: value.currency ?? "USD",
                  },
                }),
          }}
          onSay={(figure) => {
            setTyping(false);
            onSay(figure);
          }}
          onCancel={() => setTyping(false)}
        />
      )}
    </>
  );
}

const assumed = (assumptions: readonly string[]): string =>
  assumptions
    .map((each) => each.trim())
    .filter(Boolean)
    .map((each, at, all) => (at < all.length - 1 && !/[.!?]$/.test(each) ? `${each};` : each))
    .join(" ");

function Row({ label, words, children }: { label: string; words?: string; children?: ReactNode }) {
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
