// One shelf of the board (FIX-SPEC-AREAS 5 item 6, A-R15): its label (an `h2`, with a quiet count
// when the spec gives it one), then as many tiles as one row of the grid holds, never a half tile
// and never a sideways scroll. With more than a row: `All N` at the right end of the label, where
// Home's `All 17` sits. `All N` either opens the rest in place (then `Fewer` folds them) or goes
// to the page that lists them all. A shelf with nothing is not drawn: no label, no empty line.
import { type ReactNode, useId, useState } from "react";
import { Icon } from "../../../components/icon";
import { SectionLabel } from "../../../components/page";
import { useColumns } from "../../../lib/use-columns";
import { HomeSection } from "../../home";
import { allOf, FEWER } from "./board-words";
import { useFold } from "./board-folds";
import { BOARD_GRID } from "./Tile";

/** What `All N` does: open the rest here, or go where they are all listed. */
export type ShelfAll = "here" | (() => void);

export function Shelf<T>({
  id,
  label,
  count = false,
  items,
  total,
  keyOf,
  all = "here",
  table,
  whole = false,
  action,
  onAll,
  children,
}: {
  /** The shelf's key, for tests, the captures and its fold (`campaigns`). */
  id: string;
  label: string;
  /** Print the count after the label (8.1: `Campaigns · N`; `Money` and `Under way` have none). */
  count?: boolean;
  items: readonly T[];
  /** How many there are in all when `items` holds only the first of them. */
  total?: number;
  keyOf: (item: T) => string;
  all?: ShelfAll;
  /** A table in place of the grid of tiles: its head row, then at most `rows` of its rows. */
  table?: { head: ReactNode; rows: number };
  /** Every tile at once, row after row, never cut to one row (Money: the money picture's figures
   * are read together and said together). */
  whole?: boolean;
  /** A quiet link of the shelf's own at the label's right end, before `All N` (Money's
   * `Read again`). */
  action?: ReactNode;
  /** Told when `All N` opens the rest here (true) and `Fewer` folds them (false), for a shelf
   * whose rest is read only then. */
  onAll?: (open: boolean) => void;
  children: (item: T, index: number) => ReactNode;
}) {
  const [grid, columns] = useColumns();
  const [open, setOpen] = useState(false);
  const [folded, toggle] = useFold(id);
  const heading = useId();
  if (items.length === 0) return null;
  const held = Math.max(total ?? 0, items.length);
  const room = table ? table.rows : whole ? items.length : columns;
  const more = !folded && held > room;
  const shown = open ? items : items.slice(0, room);
  return (
    <section data-shelf={id} aria-labelledby={heading} className="flex flex-col gap-3">
      <div className="flex items-baseline gap-3">
        <SectionLabel id={heading} count={count ? held : undefined}>
          {/* The label folds the shelf to itself and its count (A-R64). */}
          <button
            type="button"
            aria-expanded={!folded}
            onClick={toggle}
            className="text-ink-3 transition-colors hover:text-ink"
          >
            {label}
          </button>
        </SectionLabel>
        {(more || action) && (
          <span className="ml-auto flex items-baseline gap-4">
            {action}
            {!more ? null : all === "here" ? (
              <button
                type="button"
                onClick={() => {
                  setOpen(!open);
                  onAll?.(!open);
                }}
                className={LINK}
              >
                {open ? FEWER : allOf(held)}
              </button>
            ) : (
              <button type="button" onClick={all} className={LINK}>
                {allOf(held)}
                <Icon name="right" size="xs" />
              </button>
            )}
          </span>
        )}
      </div>
      {!folded && table && (
        <div data-shelf-table="" className={TABLE}>
          {table.head}
          <ul className="m-0 list-none p-0">
            {shown.map((item, i) => (
              <Keyed key={keyOf(item)}>{children(item, i)}</Keyed>
            ))}
          </ul>
        </div>
      )}
      {!folded && !table && (
        <ul ref={grid} className={BOARD_GRID}>
          {shown.map((item, i) => (
            <Keyed key={keyOf(item)}>{children(item, i)}</Keyed>
          ))}
        </ul>
      )}
    </section>
  );
}

/** Home's quiet link at a label's right end (`All 17`). */
const LINK = "inline-flex items-center gap-1 text-meta text-ink-3 transition-colors hover:text-ink";

/** A table's sheet: a tile's paper and edge, its rows ruled by hairlines. */
const TABLE = "overflow-hidden rounded-[10px] bg-paper-2 shadow-(--shadow-card)";

const Keyed = ({ children }: { children: ReactNode }) => children;

/** A shelf of rows, as round 6 built them (`Going out`, `Open`): each row is a card waiting or an
 * item with its own move, so it stays a row, held to 760 px from the page's left edge. */
export function RowShelf({
  id,
  label,
  count,
  children,
}: {
  id: string;
  label: string;
  count?: number;
  children: ReactNode;
}) {
  return (
    <div data-shelf={id} className="max-w-[760px]">
      <HomeSection label={label} {...(count !== undefined ? { count } : {})}>
        {children}
      </HomeSection>
    </div>
  );
}
