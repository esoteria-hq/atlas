// A figure's book: a dot before the figure and its word for a screen reader (ported from old Atlas
// paper/cards.tsx `BookMark`).
import { cn } from "../lib/utils";

export type Book = "grow" | "save";

export const BOOK = {
  grow: { icon: "trend", word: "Grow", tone: "text-ink", dot: "bg-grow" },
  save: { icon: "shield", word: "Save", tone: "text-ink", dot: "bg-save" },
} as const;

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
