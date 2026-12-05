// Money shown as itself (FIX-SPEC-AREAS 4.2, A-R16): one figure a tile, at the page title's size,
// medium and tabular. A figure Atlas found (Grow or Save) wears its book's dot and word and its
// book's colour, one tile a book and a currency, never added across currencies; its foot says
// `in play` or `realized this month`, as the account does, and it opens What Atlas did. Finance's
// money picture (`finance.picture`: cash, owed to you, overdue, spent this month) is ink, one tile
// a figure and a currency, its foot saying when it was read and which apps gave that currency,
// and opens nothing; while it is read, each of its four is a quiet placeholder. Hours are never
// money; no price of Atlas is ever shown.
import type { ReactNode } from "react";
import type { FinancePicture } from "../../../../contract/generated";
import { minorMoney, preciseMoney } from "../../../../shared/money";
import { BOOK, type Book, BookMark } from "../../../components/book-mark";
import { clockOf } from "../../../lib/time";
import { cn } from "../../../lib/utils";
import type { AreaMoney } from "../area-money";
import { FIGURE, PICTURE } from "./board-words";
import { BoardTile } from "./Tile";

/** The picture's figures, in the order the board draws them. */
export const PICTURE_FIGURES = ["cash", "owed_to_you", "overdue", "spent_this_month"] as const;
export type PictureKey = (typeof PICTURE_FIGURES)[number];

/** The money picture as the board has it: being read with nothing yet, or read (`again` while the
 * user's refresh reads it again). */
export type PictureRead =
  { state: "reading" } | { state: "read"; picture: FinancePicture; again: boolean };

/** One of the picture's tiles: a placeholder while it is read, the apps that answered saying
 * none, or an amount in one currency. */
export type PictureSeen =
  | { state: "reading" }
  | { state: "none"; apps: readonly string[]; readAt: number }
  | { state: "amount"; minor: number; currency: string; apps: readonly string[]; readAt: number };

/** One figure tile: a book's figure in one currency, or one of the money picture's. */
export type Figure =
  | { id: string; book: Book; cents: number; currency: string; realized: boolean }
  | { id: string; picture: PictureKey; seen: PictureSeen };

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

/** The money picture's tiles: four placeholders while it is first read; once read, each figure in
 * each currency, `None` where the apps that answered for it hold none, and nothing for a figure no
 * app answered for. */
export function picturesOf(read: PictureRead | null): Figure[] {
  if (!read) return [];
  if (read.state === "reading")
    return PICTURE_FIGURES.map((key) => ({
      id: `picture:${key}`,
      picture: key,
      seen: { state: "reading" },
    }));
  const readAt = read.picture.read_at;
  return PICTURE_FIGURES.flatMap((key): Figure[] => {
    const { amounts, apps } = read.picture[key];
    if (apps.length === 0) return [];
    if (amounts.length === 0)
      return [{ id: `picture:${key}`, picture: key, seen: { state: "none", apps, readAt } }];
    return amounts.map((amount) => ({
      id: `picture:${key}:${amount.currency}`,
      picture: key,
      seen: {
        state: "amount",
        minor: amount.amount_minor,
        currency: amount.currency,
        apps: amount.apps,
        readAt,
      },
    }));
  });
}

export function FigureTile({ figure, onOpen }: { figure: Figure; onOpen?: () => void }) {
  let amount: string;
  let said: string;
  let label: ReactNode;
  let foot: string;
  let tone: string;
  if ("book" in figure) {
    amount = preciseMoney(figure.cents, figure.currency);
    said = BOOK[figure.book].word;
    label = (
      <span className="inline-flex items-center gap-1.5">
        <BookMark book={figure.book} />
        <span aria-hidden="true">{said}</span>
      </span>
    );
    foot = figure.realized ? FIGURE.realized : FIGURE.inPlay;
    tone = figure.book === "grow" ? "text-grow" : "text-save";
  } else {
    const { seen } = figure;
    said = PICTURE[figure.picture];
    if (seen.state === "reading") return <PictureReading id={figure.id} label={said} />;
    label = said;
    amount = seen.state === "amount" ? minorMoney(seen.minor, seen.currency) : PICTURE.none;
    foot = PICTURE.read(clockOf(new Date(seen.readAt * 1000)), seen.apps);
    tone = seen.state === "amount" ? "text-ink" : "text-ink-3";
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
        <span className="mt-1 flex-none truncate text-faint text-ink-3">{foot}</span>
      </span>
    </BoardTile>
  );
}

/** A picture's figure while the apps are read: its label, and quiet bars where the figure and its
 * foot go. */
function PictureReading({ id, label }: { id: string; label: string }) {
  return (
    <BoardTile tile="figure" face id={id} label={`${label}, ${PICTURE.reading}`}>
      <span aria-busy="true" className="flex size-full flex-col p-4">
        <span className="flex-none text-meta text-ink-3">{label}</span>
        <span data-figure-reading="" className="mt-auto block h-7 w-28 rounded-md bg-paper-3" />
        <span className="mt-2 block h-2.5 w-20 flex-none rounded-full bg-paper-3" />
      </span>
    </BoardTile>
  );
}
