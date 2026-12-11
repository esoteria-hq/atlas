// Every card's Grow, Save or Answer as the tag at the end of its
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
import { figure, type CardWorth, worthFrom, worthFromEstimate } from "../../api/worth";
import { BOOK, type Book, BookMark } from "../../components/book-mark";
import type { PillWorth } from "../../components/card-frame";
import { cn } from "../../lib/utils";
import { financialAmount, hasFigure } from "./FinancialLine";

export const CATEGORY: Record<ProductivityCategory, { word: string; dot: string; tone: string }> = {
  grow: { word: "Grow", dot: "bg-grow", tone: "text-ink" },
  save: { word: "Save", dot: "bg-save", tone: "text-ink" },
  answer: { word: "Answer", dot: "bg-answer", tone: "text-answer" },
};

export type WorkWorth = Pick<
  ExecutionCard,
  "worth" | "estimate" | "category" | "financial" | "routine_id"
>;

const financialSettled = (value: FinancialView): boolean =>
  !value.eligible || value.assessed_revision !== null || value.category !== null;

/** The researched figure's book, else the deal's, else the estimate's category, else Answer. */
export function shownCategory(work: WorkWorth): ProductivityCategory {
  const money = moneyOf(work);
  if (money.financial && hasFigure(money.financial)) return money.financial.category ?? "answer";
  if (money.financial && financialSettled(money.financial)) return "answer";
  if (money.worth) return money.worth.book;
  return money.estimate && work.category !== "answer" ? (work.category ?? "answer") : "answer";
}

export interface CategoryOf {
  /** A row's tag: only a figure shows; where the tag would say Answer, nothing. */
  figureOnly?: boolean | undefined;
  financial?: FinancialView | null | undefined;
  /** The open deal the work reaches, or the user's own figure. */
  worth?: CardWorth | undefined;
  estimate?: WorthEstimate | null | undefined;
  category?: ProductivityCategory | undefined;
}

interface Shown {
  book: Book;
  amount: string;
  mark?: "Estimate" | "Est." | "Realized" | "You said" | undefined;
}

export function CategoryTag(of: CategoryOf): ReactNode {
  const shown = shownFigure(of);
  if (!shown) return null;
  const { book, amount, mark } = shown;
  if (of.figureOnly)
    return (
      <span data-row-money="" className="inline-flex items-center gap-1.5 text-faint">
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
        book === "grow"
          ? "bg-grow-soft shadow-[inset_0_0_0_1px_var(--color-grow-line)]"
          : "bg-save-soft shadow-[inset_0_0_0_1px_var(--color-save-line)]",
      )}
    >
      <BookMark book={book} /> <span className="font-bold text-ink">{amount}</span>{" "}
      <span className="font-medium text-ink-2">{BOOK[book].word}</span>
      {mark && <span className="text-ink-3"> · {mark}</span>}
    </span>
  );
}

export function pillWorth(of: CategoryOf): PillWorth | null {
  const shown = shownFigure(of);
  return shown ? { amount: shown.amount, word: BOOK[shown.book].word } : null;
}

export function workPillWorth(work: WorkWorth): PillWorth | null {
  const money = moneyOf(work);
  return pillWorth({
    financial: money.financial,
    worth: money.worth ? worthFrom(money.worth) : undefined,
    estimate: money.estimate,
    category: work.category ?? "answer",
  });
}

/** Whether two tags print the same chip: the same amount, book and mark, or both Answer. */
export function sameChip(a: CategoryOf, b: CategoryOf): boolean {
  const one = shownFigure(a);
  const other = shownFigure(b);
  if (!one || !other) return !one && !other;
  return one.amount === other.amount && one.book === other.book && one.mark === other.mark;
}

/** The book of the figure a card's tag shows; null for an Answer. */
export const bookOf = (of: CategoryOf): Book | null => shownFigure(of)?.book ?? null;

export function workBookOf(work: WorkWorth | null | undefined): Book | null {
  const category = work ? shownCategory(work) : "answer";
  return category === "answer" ? null : category;
}

export function WorkCategoryTag({
  work,
  figureOnly = false,
}: {
  work: WorkWorth | null | undefined;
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

function shownFigure({ financial, worth, estimate, category }: CategoryOf): Shown | null {
  if (financial && hasFigure(financial)) {
    const book = financial.category === "save" ? "save" : "grow";
    const realized = (financial.history ?? []).reduce((sum, entry) => sum + entry.amount_cents, 0);
    const mark = realized > 0 ? "Realized" : financial.basis === "estimated" ? "Est." : undefined;
    return { book, amount: financialAmount(financial), mark };
  }
  if (financial && financialSettled(financial)) return null;
  const value =
    worth ??
    (estimate && category && category !== "answer" ? worthFromEstimate(estimate, category) : null);
  if (!value) return null;
  return {
    book: value.book,
    amount: figure(value),
    mark:
      value.by?.kind === "user"
        ? "You said"
        : value.by?.kind === "estimate"
          ? "Estimate"
          : undefined,
  };
}

/** The figure a card's tag shows, as the value behind it: the researched one (its `assessment`
 * says how it was worked out), else the deal's, the user's own or Atlas's estimate (its `how` and
 * `source`); null for an Answer. What `FigureSource` reads under Details. */
export function shownValue(
  of: CategoryOf,
): { financial: FinancialView } | { worth: CardWorth } | null {
  const { financial, worth, estimate, category } = of;
  if (financial && hasFigure(financial)) return { financial };
  if (financial && financialSettled(financial)) return null;
  const value =
    worth ??
    (estimate && category && category !== "answer" ? worthFromEstimate(estimate, category) : null);
  return value ? { worth: value } : null;
}

export const workMoney = (work: WorkWorth): CategoryOf => {
  const money = moneyOf(work);
  return {
    financial: money.financial,
    worth: money.worth ? worthFrom(money.worth) : undefined,
    estimate: money.estimate,
    category: work.category ?? "answer",
  };
};

function moneyOf(work: WorkWorth) {
  const brief = !!work.routine_id?.startsWith("brief:");
  return {
    financial: brief ? null : work.financial,
    worth: brief ? null : work.worth,
    estimate: brief ? null : work.estimate,
  };
}
