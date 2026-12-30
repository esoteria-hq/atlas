// One stretch of an area's lane: its name, how many it holds, and its things standing in rows, or
// in one wide sheet that scrolls itself. A key after the name folds it, kept per area; `All N`
// is there only when there is more than stands here.
import { Fragment, type ReactNode, useState } from "react";
import { Icon } from "../../../components/icon";
import type { Light } from "../../../lib/lights";
import { WalkGroup } from "../../../components/walk";
import { cn } from "../../../lib/utils";
import { ALL, allOf, FEWER } from "./board-words";
import { useFold } from "./board-folds";

/** What `All N` does: open the rest here, or go where they are all listed. */
export type ShelfAll = "here" | (() => void);

/** The most things a stretch holds before `All N`: past this a list is a better place for them. */
const SHELF_ROOM = 12;

export function Shelf<T>({
  id,
  label,
  count = false,
  items,
  total,
  keyOf,
  all = "here",
  sheet,
  action,
  onAll,
  children,
}: {
  id: string;
  label: string;
  count?: boolean;
  items: readonly T[];
  total?: number | undefined;
  keyOf: (item: T) => string;
  all?: ShelfAll;
  /** A table in place of tiles: its head row over its rows, on one sheet. */
  sheet?: { head: ReactNode; className: string; light?: Light };
  /** A quiet key of the shelf's own after its name (Money's `Read again`). */
  action?: ReactNode;
  /** Told when `All N` opens the rest here (true) and `Fewer` folds them (false), for a shelf
   * whose rest is read only then. */
  onAll?: (open: boolean) => void;
  children: (item: T, index: number) => ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const [folded] = useFold(id);
  if (items.length === 0) return null;
  const held = Math.max(total ?? 0, items.length);
  const shown = open || sheet ? items : items.slice(0, SHELF_ROOM);
  const more = !folded && held > (open && !sheet ? SHELF_ROOM : shown.length);
  const keys = (
    <>
      {action}
      {more && (
        <AllKey
          label={open ? FEWER : allOf(held)}
          shown={open ? FEWER : ALL}
          goes={all !== "here"}
          run={
            all === "here"
              ? () => {
                  setOpen(!open);
                  onAll?.(!open);
                }
              : all
          }
        />
      )}
    </>
  );
  return (
    <ShelfStop id={id} label={label} count={count ? held : undefined} keys={keys}>
      {sheet ? (
        <Panel className={sheet.className} label={label} light={sheet.light}>
          <div data-shelf-table="" className="flex min-h-0 flex-col">
            {sheet.head}
            <ul className="m-0 min-h-0 list-none overflow-y-auto p-0">
              {shown.map((item, i) => (
                <Fragment key={keyOf(item)}>{children(item, i)}</Fragment>
              ))}
            </ul>
          </div>
        </Panel>
      ) : (
        <ul data-count={Math.min(shown.length, 3)} className="work-shelf">
          {shown.map((item, i) => (
            <Fragment key={keyOf(item)}>{children(item, i)}</Fragment>
          ))}
        </ul>
      )}
    </ShelfStop>
  );
}

/** A named stretch with the key that folds it to its name. */
export function ShelfStop({
  id,
  label,
  count,
  keys,
  whole = false,
  children,
}: {
  id: string;
  label: string;
  count?: number | undefined;
  keys?: ReactNode;
  /** It takes the lane's whole height, so nothing stands under it. */
  whole?: boolean;
  children: ReactNode;
}) {
  const [folded, toggle] = useFold(id);
  return (
    <div
      data-shelf={id}
      data-whole={(whole && !folded) || undefined}
      className="group/shelf contents"
    >
      <WalkGroup
        name={label}
        count={count}
        keys={
          <>
            <button
              type="button"
              data-raw="mark"
              aria-label={label}
              aria-expanded={!folded}
              onClick={toggle}
              className={cn(
                "-ml-1 grid size-6 place-items-center rounded-[6px] text-ink-3 transition-[color,opacity] duration-150 hover:text-ink focus-visible:opacity-100",
                folded ? "opacity-100" : "opacity-0 group-hover/shelf:opacity-100",
              )}
            >
              <Icon name={folded ? "chev" : "chevl"} size="xs" />
            </button>
            {keys}
          </>
        }
      >
        {folded ? null : children}
      </WalkGroup>
    </div>
  );
}

/** One wide thing on the lane, on its own sheet; what doesn't fit it scrolls inside it. */
export function Panel({
  label,
  light,
  className,
  children,
}: {
  /** What the rule calls it. */
  label: string;
  light?: Light | undefined;
  className?: string | undefined;
  children: ReactNode;
}) {
  return (
    <div
      data-walk-item={light ?? ""}
      data-walk-name={label}
      className={cn(
        "flex min-h-0 flex-none flex-col overflow-y-auto rounded-paper-2 bg-paper-2 shadow-(--shadow-card)",
        className,
      )}
    >
      {children}
    </div>
  );
}

/** `All`: the rest, here or on the page that lists them; how many is said beside the name. */
export function AllKey({
  label,
  shown = label,
  goes = true,
  run,
}: {
  label: string;
  /** The word printed, when the count beside it says the rest. */
  shown?: string;
  goes?: boolean;
  run: () => void;
}) {
  return (
    <button
      type="button"
      data-raw="word"
      aria-label={label}
      onClick={run}
      className="ml-1 inline-flex items-center gap-1 rounded-[6px] text-meta text-ink-3 transition-colors hover:text-ink"
    >
      {shown}
      {goes && <Icon name="right" size="xs" />}
    </button>
  );
}
