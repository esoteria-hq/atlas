// One shelf of the board: its label, then as many tiles as one row of the grid holds.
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
  children,
}: {
  id: string;
  label: string;
  count?: boolean;
  items: readonly T[];
  total?: number;
  keyOf: (item: T) => string;
  all?: ShelfAll;
  children: (item: T, index: number) => ReactNode;
}) {
  const [grid, columns] = useColumns();
  const [open, setOpen] = useState(false);
  const [folded, toggle] = useFold(id);
  const heading = useId();
  if (items.length === 0) return null;
  const held = Math.max(total ?? 0, items.length);
  const more = !folded && held > columns;
  const shown = open ? items : items.slice(0, columns);
  return (
    <section data-shelf={id} aria-labelledby={heading} className="flex flex-col gap-3">
      <div className="flex items-baseline gap-3">
        <SectionLabel id={heading} count={count ? held : undefined}>
          <button
            type="button"
            aria-expanded={!folded}
            onClick={toggle}
            className="text-ink-3 transition-colors hover:text-ink"
          >
            {label}
          </button>
        </SectionLabel>
        {more && (
          <span className="ml-auto flex items-baseline gap-4">
            {all === "here" ? (
              <button type="button" onClick={() => setOpen(!open)} className={LINK}>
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
      {!folded && (
        <ul ref={grid} className={BOARD_GRID}>
          {shown.map((item, i) => (
            <Keyed key={keyOf(item)}>{children(item, i)}</Keyed>
          ))}
        </ul>
      )}
    </section>
  );
}

const LINK = "inline-flex items-center gap-1 text-meta text-ink-3 transition-colors hover:text-ink";

const Keyed = ({ children }: { children: ReactNode }) => children;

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
