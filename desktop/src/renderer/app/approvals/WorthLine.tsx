// What a piece of work is worth, in its book (a receipt's, a routine's month; a card shows the
// figure as its tag, a label; how it was worked out is under the card's Details, FigureSource.tsx,
// R131): the dot,
// the figure, the book's word and what it rests on; "How?" opens the arithmetic and where the
// numbers came from (Akash: show where and how each piece of work gets its dollars). On a card it
// also says how to correct Atlas: "Wrong?" with Set the right figure, opening a small field for the
// figure and its book (saying "it's worth 30k" works too, unnamed on the card); the user's own figure reads
// "You said" and can be forgotten, bringing Atlas's back (approval.value).
import { type FormEvent, useRef, useState } from "react";
import type { OwnFigure } from "../../api/own-figure";
import { figure, figureFrom, type Worth } from "../../api/worth";
import { BOOK, type Book, BookMark } from "../../components/book-mark";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import { FoldLayer } from "../../components/open-layer";

/** `onSay`: the card takes the rep's own figure (null forgets it); without it, no "Wrong?". */
export function WorthLine({ worth, onSay }: { worth: Worth; onSay?: (said: OwnFigure) => void }) {
  const [open, setOpen] = useState(false);
  const how = useRef<HTMLButtonElement>(null);
  const yours = !!worth.yours;
  return (
    <div className="flex flex-col gap-1.5 rounded-[10px] bg-paper px-3 py-2 text-meta">
      <p className="m-0 flex flex-wrap items-center gap-x-2 gap-y-0.5">
        <span className="inline-flex items-center gap-1.5 text-row leading-[1.55] font-medium text-ink tabular-nums">
          <BookMark book={worth.book} />
          {figure(worth)}
        </span>
        <span className="font-medium text-ink-2">{BOOK[worth.book].word}</span>
        {worth.basis && <span className="text-ink-3">· {worth.basis}</span>}
        {yours ? (
          <span className="font-medium text-ink-2">· You said</span>
        ) : (
          worth.estimate && <span className="text-ink-3">· Atlas&apos;s estimate</span>
        )}
        {hasHow(worth, onSay) && (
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
        {/* Open, How? is a layer (R138): Escape folds it first, focus back on How?. */}
        {open && <FoldLayer onClose={() => setOpen(false)} back={how} />}
      </p>
      {open && <WorthHow worth={worth} onSay={onSay} />}
    </div>
  );
}

/** Whether a figure has a How? to open: its arithmetic, its source, or a Wrong? on a card. */
export const hasHow = (worth: Worth, onSay?: unknown): boolean =>
  !!(worth.how || worth.source || onSay);

/** How the figure was worked out, where it was read, whether it counts, and Wrong? (with `onSay`,
 * a card's own figure): Set the right figure, and Forget my figure for the rep's own. */
export function WorthHow({ worth, onSay }: { worth: Worth; onSay?: (said: OwnFigure) => void }) {
  const [typing, setTyping] = useState(false);
  const yours = !!worth.yours;
  return (
    <>
      <dl className="m-0 grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-0.5 border-t border-hair-2 pt-1.5 first:border-t-0 first:pt-0">
        {worth.how && (
          <>
            <dt className="text-ink-3">Worked out</dt>
            <dd className="m-0 min-w-0 text-ink tabular-nums [overflow-wrap:anywhere]">
              {worth.how}
            </dd>
          </>
        )}
        {worth.source && !yours && (
          <>
            <dt className="text-ink-3">From</dt>
            <dd className="m-0 min-w-0 text-ink-2 [overflow-wrap:anywhere]">{worth.source}</dd>
          </>
        )}
        {worth.estimate && !yours && (
          <>
            <dt className="text-ink-3">Counts</dt>
            <dd className="m-0 min-w-0 text-ink-2 [overflow-wrap:anywhere]">
              Never toward the month: it is only an estimate.
            </dd>
          </>
        )}
        {onSay && (
          <>
            <dt className="text-ink-3">Wrong?</dt>
            <dd className="m-0 flex min-w-0 flex-wrap items-center gap-x-1.5 gap-y-1 text-ink-2">
              <button
                data-raw="word"
                type="button"
                onClick={() => setTyping(true)}
                className="rounded-[6px] px-0.5 font-medium whitespace-nowrap text-ink transition-colors hover:bg-paper-2"
              >
                Set the right figure
              </button>
              {yours && (
                <button
                  type="button"
                  onClick={() => onSay({ amount_cents: null })}
                  className="ml-auto rounded-[6px] px-1 text-ink-3 underline decoration-hair underline-offset-[3px] transition-colors hover:text-ink"
                >
                  Forget my figure
                </button>
              )}
            </dd>
          </>
        )}
      </dl>
      {typing && onSay && (
        <FigureField
          worth={worth}
          onSay={(said) => {
            setTyping(false);
            onSay(said);
          }}
          onCancel={() => setTyping(false)}
        />
      )}
    </>
  );
}

/** The rep's figure typed ("30k", "$30,000"), in the card's currency, and its book. */
export function FigureField({
  worth,
  onSay,
  onCancel,
}: {
  worth: Worth;
  onSay: (said: OwnFigure) => void;
  onCancel: () => void;
}) {
  const [typed, setTyped] = useState("");
  const [book, setBook] = useState<Book>(worth.book);
  const currency = worth.other?.currency ?? "USD";
  const amount = figureFrom(typed);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (amount !== null) onSay({ amount_cents: Math.round(amount * 100), currency, book });
  };
  return (
    <form
      onSubmit={submit}
      className="flex flex-wrap items-center gap-2 border-t border-hair-2 pt-2"
    >
      <label className="flex items-center gap-1.5">
        <span className="text-ink-3">{currency}</span>
        <input
          aria-label="Your figure"
          autoFocus
          inputMode="decimal"
          placeholder="30k"
          className="h-8 w-28 rounded-[10px] bg-paper-2 px-2.5 text-body tabular-nums shadow-[inset_0_0_0_1px_var(--color-hair)] outline-none focus:shadow-[inset_0_0_0_1.5px_var(--color-ink)]"
          value={typed}
          onChange={(event) => setTyped(event.target.value)}
        />
      </label>
      <div role="group" aria-label="Book" className="flex items-center gap-1">
        {(["grow", "save"] as const).map((each) => (
          <button
            data-raw="chip"
            key={each}
            type="button"
            aria-pressed={book === each}
            onClick={() => setBook(each)}
            className={cn(
              "inline-flex h-7 items-center gap-1.5 rounded-full px-2.5 text-ink-2 transition-colors hover:text-ink",
              book === each &&
                "bg-paper-2 font-medium text-ink shadow-[inset_0_0_0_1px_var(--color-hair)]",
            )}
          >
            <span aria-hidden="true" className={cn("size-[7px] rounded-full", BOOK[each].dot)} />
            {BOOK[each].word}
          </button>
        ))}
      </div>
      <div className="ml-auto flex items-center gap-1.5">
        <Button size="sm" variant="ghost" type="button" onClick={onCancel}>
          Cancel
        </Button>
        <Button size="sm" variant="primary" type="submit" disabled={amount === null}>
          Use my figure
        </Button>
      </div>
    </form>
  );
}
