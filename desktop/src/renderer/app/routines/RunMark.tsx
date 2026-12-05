// A routine run's mark at the start of its row: the pause mark while it waits on the user, else a
// dot.
import { BOOK, type Book } from "../../components/book-mark";
import { Icon } from "../../components/icon";
import { cn } from "../../lib/utils";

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
