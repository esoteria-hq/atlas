// A routine run's mark at the start of its row (Fable 2026-11-13: plum is Atlas working, never a
// run's state). Waiting on the user is the pause mark, never a dot. A run that found something is a
// dot: in its book's colour when what it found carries money (cobalt Grow, oxblood Save), else ink.
// A run with nothing new is the faint dot. The engine does not yet say a run's book, so today every
// find is ink; the colour lights up when it does.
import { BOOK, type Book } from "../../components/book-mark";
import { Icon } from "../../components/icon";
import { cn } from "../../lib/utils";

/** Where a run stands, as its row's mark says it. */
export type RunState = "waiting" | "found" | "quiet";

export function RunMark({ state, book }: { state: RunState; book?: Book | null }) {
  if (state === "waiting")
    return (
      <span
        aria-hidden="true"
        data-dot="waiting"
        className="mt-[3px] grid size-[14px] place-items-center text-ink"
      >
        <Icon name="pause" size="xs" />
      </span>
    );
  return (
    <span
      aria-hidden="true"
      data-dot={state}
      data-book={state === "found" && book ? book : undefined}
      className={cn(
        "mt-[7px] ml-[3.5px] size-[7px] rounded-full",
        state === "quiet" ? "bg-ink-4" : book ? BOOK[book].dot : "bg-ink",
      )}
    />
  );
}
