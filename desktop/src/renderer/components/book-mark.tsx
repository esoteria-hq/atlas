// Money as every page says it: its book's dot, the figure, then what it is ("$5,000 to earn").
// Ported from old Atlas paper/cards.tsx `BookMark`.
import { cn } from "../lib/utils";
import { bookWord } from "../lib/words";

export type Book = "grow" | "save";

const DOT = { grow: "bg-grow", save: "bg-save" } as const;

/** Money as every row draws it: its dot, the figure, then its word; where the row has no room the
 * word is a screen reader's alone. */
export function Money({
  book,
  figure,
  done = false,
  word = false,
  className,
}: {
  book: Book;
  figure: string;
  /** It has happened ("earned"), and isn't what may ("to earn"). */
  done?: boolean;
  word?: boolean;
  className?: string;
}) {
  return (
    <span
      className={cn(
        "inline-flex flex-none items-center gap-1.5 text-faint whitespace-nowrap",
        className,
      )}
    >
      <BookMark book={book} />
      <span className="font-bold text-ink">{figure}</span>{" "}
      <span className={word ? "font-medium text-ink-2" : "sr-only"}>{bookWord(book, done)}</span>
    </span>
  );
}

/** The dot before a figure. It says nothing by itself: the word after the figure does. */
export function BookMark({ book, className }: { book: Book; className?: string }) {
  return (
    <span
      aria-hidden="true"
      className={cn(
        "inline-block size-[7px] flex-none rounded-full align-[0.08em]",
        DOT[book],
        className,
      )}
    />
  );
}
