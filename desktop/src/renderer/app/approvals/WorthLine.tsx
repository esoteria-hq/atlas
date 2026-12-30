// What a piece of work is worth, in its book (a receipt's, a routine's month; a card shows the
// figure as its tag, a label; how it was worked out is under the card's Details, FigureSource.tsx):
// the dot, the figure, the book's word and what it rests on; "How?" opens the arithmetic and
// where the numbers came from (show where and how each piece of work gets its dollars). The user's
// own figure reads "You said".
import { useRef, useState } from "react";
import { figure, type CardWorth } from "../../api/worth";
import { BookMark } from "../../components/book-mark";
import { FoldLayer } from "../../components/open-layer";
import { bookWord } from "../../lib/words";
import { PRESS_ROOM } from "../../components/ui/press-room";
import { cn } from "../../lib/utils";

export function WorthLine({ worth }: { worth: CardWorth }) {
  const [open, setOpen] = useState(false);
  const how = useRef<HTMLButtonElement>(null);
  const yours = worth.by?.kind === "user";
  const estimate = worth.by?.kind === "estimate";
  return (
    <div className="flex flex-col gap-1.5 rounded-[10px] bg-paper px-3 py-2 text-meta">
      <p className="m-0 flex flex-wrap items-center gap-x-2 gap-y-0.5">
        <span className="inline-flex items-center gap-1.5 text-row leading-[1.55] font-medium text-ink">
          <BookMark book={worth.book} />
          {figure(worth)}
        </span>
        <span className="font-medium text-ink-2">{bookWord(worth.book)}</span>
        {worth.basis && <span className="text-ink-3">· {worth.basis}</span>}
        {yours ? (
          <span className="font-medium text-ink-2">· You said</span>
        ) : (
          estimate && <span className="text-ink-3">· Atlas&apos;s estimate</span>
        )}
        {(worth.note?.how || worth.note?.source) && (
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
      {open && <WorthHow worth={worth} />}
    </div>
  );
}

/** How the figure was worked out, where it was read, and whether it counts. */
export function WorthHow({ worth }: { worth: CardWorth }) {
  const yours = worth.by?.kind === "user";
  const estimate = worth.by?.kind === "estimate";
  return (
    <dl className="m-0 grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-0.5 border-t border-hair-2 pt-1.5 first:border-t-0 first:pt-0">
      {worth.note?.how && (
        <>
          <dt className="text-ink-3">Worked out</dt>
          <dd className="m-0 min-w-0 text-ink [overflow-wrap:anywhere]">{worth.note.how}</dd>
        </>
      )}
      {worth.note?.source && !yours && (
        <>
          <dt className="text-ink-3">From</dt>
          <dd className="m-0 min-w-0 text-ink-2 [overflow-wrap:anywhere]">{worth.note.source}</dd>
        </>
      )}
      {estimate && (
        <>
          <dt className="text-ink-3">Counts</dt>
          <dd className="m-0 min-w-0 text-ink-2 [overflow-wrap:anywhere]">
            Never toward the month: it is only an estimate.
          </dd>
        </>
      )}
    </dl>
  );
}
