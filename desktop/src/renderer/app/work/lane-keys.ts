// The arrows on an area's lane, by where things stand: up and down inside a column, left and right
// to the next one, to whatever is level with where the user is. What the keyboard lands on comes
// whole into view.
import type { FocusEvent, KeyboardEvent } from "react";

const SAME_PX = 8;

/** The row an arrow goes to from `from`; undefined when nothing can be told from where rows are. */
export function rowTowards(
  key: string,
  from: HTMLElement,
  rows: readonly HTMLElement[],
): HTMLElement | null | undefined {
  const at = from.getBoundingClientRect();
  if (at.width === 0) return undefined;
  const stand = rows
    .filter((row) => row !== from)
    .map((row) => ({ row, box: row.getBoundingClientRect() }));
  const [side, by] =
    key === "ArrowRight"
      ? ["left", 1]
      : key === "ArrowLeft"
        ? ["left", -1]
        : key === "ArrowDown"
          ? ["top", 1]
          : key === "ArrowUp"
            ? ["top", -1]
            : [null, 0];
  if (side === "top") {
    const column = stand
      .filter(({ box }) => Math.abs(box.left - at.left) <= SAME_PX && (box.top - at.top) * by > 0)
      .sort((a, b) => (a.box.top - b.box.top) * by);
    return column[0]?.row ?? null;
  }
  if (side === "left") {
    const past = stand.filter(({ box }) => (box.left - at.left) * by > SAME_PX);
    if (past.length === 0) return null;
    const next = Math.min(...past.map(({ box }) => (box.left - at.left) * by));
    return (
      past
        .filter(({ box }) => (box.left - at.left) * by <= next + SAME_PX)
        .sort((a, b) => Math.abs(a.box.top - at.top) - Math.abs(b.box.top - at.top))[0]?.row ?? null
    );
  }
  return undefined;
}

/** Takes an arrow pressed on a row of the lane; anything else, or a card opened on it, is left. */
export function laneKeys(event: KeyboardEvent<HTMLElement>): void {
  if (event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return;
  const from = event.target;
  if (!(from instanceof HTMLElement) || !from.matches("[data-roving]")) return;
  if (from.closest("[data-need], [data-opening-card]")) return;
  const rows = [...event.currentTarget.querySelectorAll<HTMLElement>("[data-roving]")].filter(
    (row) => !row.closest("[data-need], [data-opening-card], [hidden], [inert]"),
  );
  const to = rowTowards(event.key, from, rows);
  if (to === undefined) return;
  event.preventDefault();
  event.stopPropagation();
  to?.focus({ preventScroll: true });
}

/** Brings what the keyboard landed on, or a card opened on the lane, whole into view along the
 * lane, and down its own list. */
export function laneFollows(event: FocusEvent<HTMLElement>): void {
  const row = event.target;
  const opened = row.matches("[data-opening-card]");
  if (!opened && document.documentElement.dataset.keyboard === undefined) return;
  const lane = row.closest<HTMLElement>("[data-walk-lane]");
  if (!lane || (!opened && !row.matches("[data-roving]"))) return;
  const thing = row.closest<HTMLElement>("[data-walk-item]") ?? row;
  const view = lane.getBoundingClientRect();
  const gutter = Number.parseFloat(getComputedStyle(lane).scrollPaddingLeft) || 0;
  const wide = view.width - gutter * 2;
  const box = thing.getBoundingClientRect();
  // Something wider than the lane shows its start.
  const past = Math.max(
    0,
    Math.min(box.right - (view.right - gutter), box.left - view.left - gutter),
  );
  const before = Math.min(0, box.left - view.left - gutter);
  const by = before || (box.width > wide ? box.left - view.left - gutter : past);
  // At once: what a key does never waits on motion.
  if (by) lane.scrollLeft += by;
  const list = row.closest("ul");
  if (!list || list.scrollHeight <= list.clientHeight + 1) return;
  const [inner, own] = [list.getBoundingClientRect(), row.getBoundingClientRect()];
  if (own.bottom > inner.bottom) list.scrollBy({ top: own.bottom - inner.bottom + SAME_PX });
  else if (own.top < inner.top) list.scrollBy({ top: own.top - inner.top - SAME_PX });
}
