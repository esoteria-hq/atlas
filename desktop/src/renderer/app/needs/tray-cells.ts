// The things on Needs you's tray: finding one, its box on the lane, and a copy of it to move.

export interface Box {
  readonly x: number;
  readonly y: number;
  readonly w: number;
  readonly h: number;
}

export const CELL = "[data-need-cell]";

export const cellOf = (target: EventTarget | null): HTMLElement | null =>
  target instanceof Element ? target.closest<HTMLElement>(CELL) : null;

/** The things on the lane in the order they are laid: the open card first in its group, wherever in
 * the queue it is. */
export function laidCells(lane: HTMLElement): HTMLElement[] {
  const cells = [...lane.querySelectorAll<HTMLElement>(CELL)];
  const leads = cells.find((cell) => cell.dataset.leads !== undefined);
  if (!leads) return cells;
  const others = cells.filter((cell) => cell !== leads);
  const first = cells.findIndex((cell) => cell.parentElement === leads.parentElement);
  return [...others.slice(0, first), leads, ...others.slice(first)];
}

/** A copy that answers to none of the names the page finds the thing by. */
export function copyOf(thing: HTMLElement): HTMLElement {
  const copy = document.createElement("div");
  copy.className = thing.className;
  for (const kept of ["open"] as const)
    if (thing.dataset[kept] !== undefined) copy.dataset[kept] = "";
  for (const child of thing.childNodes) copy.append(child.cloneNode(true));
  for (const one of copy.querySelectorAll<HTMLElement>("*"))
    for (const name of NAMES) one.removeAttribute(name);
  return copy;
}

/** What names a thing on the page, which its picture must not. */
const NAMES = [
  "id",
  "data-need-cell",
  "data-need",
  "data-need-row",
  "data-list-key",
  "data-card",
  "data-roving",
  "data-walk-item",
  "data-main-key",
  "data-flick",
];

export function same(was: ReadonlyMap<string, Box>, now: ReadonlyMap<string, Box>): boolean {
  if (was.size !== now.size) return false;
  for (const [key, a] of now) {
    const b = was.get(key);
    if (!b || a.x !== b.x || a.y !== b.y || a.w !== b.w || a.h !== b.h) return false;
  }
  return true;
}

/** The nearest thing one way from `cell`: beside it in its row, or over or under it. */
export function neighbour(cell: HTMLElement, key: string): HTMLElement | null {
  const cells = [
    ...(cell.closest("[data-walk-lane]")?.querySelectorAll<HTMLElement>(CELL) ?? []),
  ].filter((one) => !one.dataset.away);
  const at = cell.getBoundingClientRect();
  if (!at.width) {
    const by = key === "ArrowRight" || key === "ArrowDown" ? 1 : -1;
    return cells[cells.indexOf(cell) + by] ?? null;
  }
  const mid = at.top + Math.min(at.height, 80) / 2;
  let best: HTMLElement | null = null;
  let near = Number.POSITIVE_INFINITY;
  for (const one of cells) {
    if (one === cell) continue;
    const box = one.getBoundingClientRect();
    const beside = box.top <= mid && box.bottom >= mid;
    const over = Math.abs(box.left - at.left) < 4;
    const off =
      key === "ArrowRight" && beside
        ? box.left - at.left
        : key === "ArrowLeft" && beside
          ? at.left - box.left
          : key === "ArrowDown" && over
            ? box.top - at.top
            : key === "ArrowUp" && over
              ? at.top - box.top
              : 0;
    if (off > 1 && off < near) {
      near = off;
      best = one;
    }
  }
  return best;
}
