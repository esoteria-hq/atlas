// A figure's book (brand v5, from old Atlas paper/cards.tsx `BookMark`): a dot before the figure,
// cobalt for Grow (money made) or oxblood for Save (money kept). The figure itself stays ink:
// colour is only ever a dot. A screen reader hears the word, since a colour alone says nothing.
import { cn } from "../lib/utils";

export type Book = "grow" | "save";

export const BOOK = {
  grow: { icon: "trend", word: "Grow", tone: "text-ink", dot: "bg-grow" },
  save: { icon: "shield", word: "Save", tone: "text-ink", dot: "bg-save" },
} as const;

/** The book's dot, and its word for a screen reader, ahead of the figure it marks. */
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
