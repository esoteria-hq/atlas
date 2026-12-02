// Every card's Grow, Save or Answer (GLOSSARY: Card category, Worth) as the tag at the end of its
// top line, beside its time or "‹ 1 of 3 ›" (the user, 2026-10-23: no line of its own under the
// content). Grow and Save show only beside a figure ("● $14,000 Grow"); the tag is a label and opens
// nothing. The figure is the financial engine's researched one (FinancialLine), else the open deal
// the work reaches or the user's own, marked "You said" (WorthLine), else Atlas's estimate, marked
// "Estimate"; with none, the card is an Answer, grey, a question card included. A card of Atlas's
// work reads it off that work (`WorkCategoryTag`); a card with no work behind it (one in a chat)
// carries none, and a built-in brief carries no money.
import type { ReactNode } from "react";
import type {
  ExecutionCard,
  FinancialView,
  ProductivityCategory,
  WorthEstimate,
} from "../../../contract/generated";
import { figure, type Worth, worthFrom, worthFromEstimate } from "../../api/worth";
import { BOOK, type Book, BookMark } from "../../components/book-mark";
import type { PillWorth } from "../../components/card-frame";
import { cn } from "../../lib/utils";
import { financialAmount, hasFigure } from "./FinancialLine";

export const CATEGORY: Record<ProductivityCategory, { word: string; dot: string; tone: string }> = {
  grow: { word: "Grow", dot: "bg-grow", tone: "text-grow" },
  save: { word: "Save", dot: "bg-save", tone: "text-save" },
  answer: { word: "Answer", dot: "bg-answer", tone: "text-answer" },
};

/** What the work behind a card says of its worth: its research, deal, estimate and category. */
export type WorkWorth = Pick<
  ExecutionCard,
  "worth" | "estimate" | "category" | "financial" | "routine_id"
>;

/** The book a card of Atlas's work shows: its researched figure's, its deal's, else its category
 * beside Atlas's estimate, else Answer. */
export function shownCategory(work: WorkWorth): ProductivityCategory {
  const money = moneyOf(work);
  if (money.financial && hasFigure(money.financial)) return money.financial.category ?? "answer";
  if (money.worth) return money.worth.book;
  return money.estimate && work.category !== "answer" ? (work.category ?? "answer") : "answer";
}

export interface CategoryOf {
  /** A row's tag (N2, Akash 2026-11-10): only a figure is shown; where the tag would say Answer,
   * nothing. The open card keeps its Answer. */
  figureOnly?: boolean;
  /** The financial engine's researched figure for the work. */
  financial?: FinancialView | null;
  /** The open deal the work reaches, or the user's own figure. */
  worth?: Worth;
  estimate?: WorthEstimate | null;
  category?: ProductivityCategory;
}

/** A figure as the tag shows it. */
interface Shown {
  book: Book;
  amount: string;
  /** Whose figure it is when not Atlas's researched one or a deal's. */
  mark?: "Estimate" | "You said";
}

/** A card's tag for its top line: a label, never a key (how Atlas worked the figure out is the
 * engine's, not the user's: the user, 2026-10-26). */
export function CategoryTag(of: CategoryOf): ReactNode {
  const shown = shownFigure(of);
  if (!shown) return of.figureOnly ? null : <AnswerTag />;
  const { book, amount, mark } = shown;
  // On a row (R26): no fill, the dot and book word first and the figure last, right-aligned in
  // tabular figures, so every row's figure ends on one edge and the eye can run down them.
  if (of.figureOnly)
    return (
      <span data-row-money="" className="inline-flex items-center gap-1.5 text-faint">
        {/* The dot alone: the book's word is printed beside it, so it is said once. */}
        <span
          aria-hidden="true"
          className={cn("inline-block size-[7px] flex-none rounded-full", BOOK[book].dot)}
        />
        <span className="font-medium text-ink-2">{BOOK[book].word}</span>
        {mark && <span className="text-ink-3"> · {mark}</span>}{" "}
        <span data-row-figure="" className="text-right font-bold text-ink tabular-nums">
          {amount}
        </span>
      </span>
    );
  // Spaces between the parts, so a screen reader hears "$14,000 Grow · Estimate".
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-faint tabular-nums",
        book === "grow" ? "bg-grow-soft" : "bg-save-soft",
      )}
    >
      <BookMark book={book} /> <span className="font-bold text-ink">{amount}</span>{" "}
      <span className="font-medium text-ink-2">{BOOK[book].word}</span>
      {mark && <span className="text-ink-3"> · {mark}</span>}
    </span>
  );
}

/** The worth a card's state pill says after its outcome: the figure its tag shows with its book
 * ("$14,000", "Grow"), else Answer. */
export function pillWorth(of: CategoryOf): PillWorth {
  const shown = shownFigure(of);
  return shown ? { amount: shown.amount, word: BOOK[shown.book].word } : { word: "Answer" };
}

/** The worth a stuck card of Atlas's work says after Paused. */
export function workPillWorth(work: WorkWorth): PillWorth {
  const money = moneyOf(work);
  return pillWorth({
    financial: money.financial,
    worth: money.worth ? worthFrom(money.worth) : undefined,
    estimate: money.estimate,
    category: work.category ?? "answer",
  });
}

/** Whether two tags print the same chip (R190, Q-R11): the same amount as drawn, book and mark,
 * or both an Answer. Decided on what is printed, never on ids. */
export function sameChip(a: CategoryOf, b: CategoryOf): boolean {
  const one = shownFigure(a);
  const other = shownFigure(b);
  if (!one || !other) return !one && !other;
  return one.amount === other.amount && one.book === other.book && one.mark === other.mark;
}

/** The book of the figure a card's tag shows, which its main key's dot follows; null for an
 * Answer. */
export const bookOf = (of: CategoryOf): Book | null => shownFigure(of)?.book ?? null;

/** The book of the figure a card of Atlas's work shows (`WorkCategoryTag`). */
export function workBookOf(work: WorkWorth | null | undefined): Book | null {
  const category = work ? shownCategory(work) : "answer";
  return category === "answer" ? null : category;
}

/** The tag of a card the work behind it makes; none with no work behind it, as a card in a chat
 * (a question asked there, a check there) carries none. */
export function WorkCategoryTag({
  work,
  figureOnly = false,
}: {
  work: WorkWorth | null | undefined;
  /** A row's tag: a figure or nothing (N2). */
  figureOnly?: boolean;
}): ReactNode {
  if (!work) return null;
  const money = moneyOf(work);
  return (
    <CategoryTag
      figureOnly={figureOnly}
      financial={money.financial}
      worth={money.worth ? worthFrom(money.worth) : undefined}
      estimate={money.estimate}
      category={work.category ?? "answer"}
    />
  );
}

/** A card with no figure: Answer, grey, a label and never a key; no dot, which only Grow and Save
 * wear. */
function AnswerTag() {
  return (
    <span className="inline-block rounded-full bg-paper px-2 py-0.5 text-faint font-medium text-answer">
      Answer
    </span>
  );
}

function shownFigure({ financial, worth, estimate, category }: CategoryOf): Shown | null {
  if (financial && hasFigure(financial)) {
    const book = financial.category === "save" ? "save" : "grow";
    return { book, amount: financialAmount(financial) };
  }
  const value =
    worth ??
    (estimate && category && category !== "answer" ? worthFromEstimate(estimate, category) : null);
  if (!value) return null;
  return {
    book: value.book,
    amount: figure(value),
    mark: value.yours ? "You said" : value.estimate ? "Estimate" : undefined,
  };
}

/** The figure a card's tag shows, as the value behind it: the researched one (its `assessment`
 * says how it was worked out), else the deal's, the user's own or Atlas's estimate (its `how` and
 * `source`); null for an Answer. What `FigureSource` reads under Details (R131). */
export function shownValue(
  of: CategoryOf,
): { financial: FinancialView; book: Book } | { worth: Worth } | null {
  const { financial, worth, estimate, category } = of;
  if (financial && hasFigure(financial))
    return { financial, book: financial.category === "save" ? "save" : "grow" };
  const value =
    worth ??
    (estimate && category && category !== "answer" ? worthFromEstimate(estimate, category) : null);
  return value ? { worth: value } : null;
}

/** The money a work card may show, for its tag and its figure's source. */
export const workMoney = (work: WorkWorth): CategoryOf => {
  const money = moneyOf(work);
  return {
    financial: money.financial,
    worth: money.worth ? worthFrom(money.worth) : undefined,
    estimate: money.estimate,
    category: work.category ?? "answer",
  };
};

/** The money a card of Atlas's work may show: none for a built-in brief, whatever stale research
 * or deal it once reached. */
function moneyOf(work: WorkWorth) {
  const brief = !!work.routine_id?.startsWith("brief:");
  return {
    financial: brief ? null : work.financial,
    worth: brief ? null : work.worth,
    estimate: brief ? null : work.estimate,
  };
}
