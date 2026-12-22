// A figure's book: a dot before the figure and its word for a screen reader (ported from old Atlas
// paper/cards.tsx `BookMark`).
import { cn } from "../lib/utils";

export type Book = "grow" | "save";

export const BOOK = {
  grow: { icon: "trend", word: "Grow", tone: "text-ink", dot: "bg-grow" },
  save: { icon: "shield", word: "Save", tone: "text-ink", dot: "bg-save" },
} as const;

/** Money as every row draws it: its dot, the figure, then its word unless the row has no room. */
export function Money({
  book,
  figure,
  word = false,
  className,
}: {
  book: Book;
  figure: string;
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
      {word ? (
        <span
          aria-hidden="true"
          className={cn("size-[7px] flex-none rounded-full", BOOK[book].dot)}
        />
      ) : (
        <BookMark book={book} />
      )}
      <span className="font-bold text-ink">{figure}</span>
      {word && <span className="font-medium text-ink-2">{BOOK[book].word}</span>}
    </span>
  );
}

export function BookMark({ book, className }: { book: Book; className?: string }) {
  return (
    <>
      <span
        aria-hidden="true"
        className={cn(
          "inline-block size-[7px] flex-none rounded-full align-[0.08em]",
          BOOK[book].dot,
          className?.replace(/\btext-\S+/g, ""),
        )}
      />
      <span className="sr-only">{BOOK[book].word}: </span>
    </>
  );
}
