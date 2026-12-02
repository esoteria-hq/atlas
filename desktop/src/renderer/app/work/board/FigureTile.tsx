// Money shown as itself (FIX-SPEC-AREAS 4.2, A-R16): one figure a tile, at the page title's size,
// medium and tabular. A figure Atlas found (Grow or Save) wears its book's dot and word and its
// book's colour, one tile a book and a currency, never added across currencies; its foot says
// `in play` or `realized this month`, as the account does, and it opens What Atlas did. A balance
// (`Owed to you`, `Due from you`, `Cash`, from areas ask 6 (V34)'s `finance.picture`) is ink, says
// `as of <time>` and opens nothing. Hours are never money; no price of Atlas is ever shown.
import type { ReactNode } from "react";
import { preciseMoney } from "../../../../shared/money";
import { BOOK, type Book, BookMark } from "../../../components/book-mark";
import { clockOf } from "../../../lib/time";
import { cn } from "../../../lib/utils";
import type { AreaMoney } from "../area-money";
import { FIGURE } from "./board-words";
import { BoardTile } from "./Tile";

/** What areas ask 6 (`finance.picture`) is asked to return (round 6's Now, kept). */
export interface FinancePicture {
  owed_to_you: number;
  due_from_you: number;
  cash: number;
  currency: string;
  /** Unix seconds. */
  as_of: number;
}

/** One figure tile: a book's figure in one currency, or a balance. */
export type Figure =
  | { id: string; book: Book; cents: number; currency: string; realized: boolean }
  | { id: string; balance: "owed" | "due" | "cash"; cents: number; currency: string; asOf: number };

/** An area's figures, one a book and currency, Grow first. */
export function figuresOf(money: AreaMoney | null): Figure[] {
  if (!money) return [];
  return (["grow", "save"] as const).flatMap((book) =>
    money.figures
      .filter((f) => f.book === book && f.amount_cents !== 0)
      .map((f) => ({
        id: `${book}:${f.currency}`,
        book,
        cents: f.amount_cents,
        currency: f.currency,
        realized: money.realized,
      })),
  );
}

/** The three balances from the money picture; none until it is sent. */
export function balancesOf(picture: FinancePicture | null): Figure[] {
  if (!picture) return [];
  const asOf = picture.as_of;
  const { currency } = picture;
  return [
    { id: "owed", balance: "owed", cents: picture.owed_to_you, currency, asOf },
    { id: "due", balance: "due", cents: picture.due_from_you, currency, asOf },
    { id: "cash", balance: "cash", cents: picture.cash, currency, asOf },
  ];
}

export function FigureTile({ figure, onOpen }: { figure: Figure; onOpen?: () => void }) {
  const amount = preciseMoney(figure.cents, figure.currency);
  let label: ReactNode;
  let said: string;
  let foot: string;
  let tone: string;
  if ("book" in figure) {
    label = (
      <span className="inline-flex items-center gap-1.5">
        <BookMark book={figure.book} />
        <span aria-hidden="true">{BOOK[figure.book].word}</span>
      </span>
    );
    said = BOOK[figure.book].word;
    foot = figure.realized ? FIGURE.realized : FIGURE.inPlay;
    tone = figure.book === "grow" ? "text-grow" : "text-save";
  } else {
    said = FIGURE[figure.balance];
    label = said;
    foot = FIGURE.asOf(clockOf(new Date(figure.asOf * 1000)));
    tone = "text-ink";
  }
  return (
    <BoardTile
      tile="figure"
      face
      id={figure.id}
      label={`${said}, ${amount}`}
      description={foot}
      {...(onOpen ? { onOpen } : {})}
    >
      <span className="flex size-full flex-col p-4">
        <span className="flex-none text-meta text-ink-3">{label}</span>
        {/* One display step larger (V-R8); the figure's own text box is the drawn thing. */}
        <span className="mt-auto truncate">
          <span
            data-figure=""
            data-tile-visual=""
            className={cn("text-hero font-medium tabular-nums", tone)}
          >
            {amount}
          </span>
        </span>
        <span className="mt-1 flex-none text-faint text-ink-3">{foot}</span>
      </span>
    </BoardTile>
  );
}
