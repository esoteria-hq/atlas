// Which row of Needs you's tray each thing keeps, and what the open card leaves of the last.
import { CELL } from "./tray-cells";

/** Shorter than this a tile lies down: its plate beside its words. */
const LIES_PX = 160;
/** And shorter than this it has room for one line of its title. */
const SLIM_PX = 92;

/** The open card is as wide as this many tiles. */
const ACROSS = 3;

const leads = (cell: HTMLElement) => cell.dataset.leads !== undefined;

/** Gives each thing a row and leaves it there, so what goes closes its own row sideways and no
 * other thing changes place. Only the last of a row far longer than the rest moves over. The open
 * card alone always stands first in its group, at the top (`order` in needs-tray.css); shut, it
 * goes back to its own row. */
export function arrange(lane: HTMLElement | null, kept: Map<string, number>, left: number) {
  for (const grid of lane?.querySelectorAll<HTMLElement>(".need-rows") ?? []) {
    const count = tracksOf(grid).length;
    const cells = [...grid.querySelectorAll<HTMLElement>(CELL)];
    if (!count || !cells.length) continue;
    const long = Array.from({ length: count }, () => 0);
    const spans = (cell: HTMLElement) =>
      cell.dataset.open === undefined ? 1 : Number(cell.style.getPropertyValue("--span")) || 1;
    const add = (cell: HTMLElement, row: number, by: 1 | -1) => {
      const wide = cell.dataset.open === undefined ? 1 : ACROSS;
      for (let at = row; at < Math.min(count, row + spans(cell)); at++)
        long[at] = (long[at] ?? 0) + wide * by;
    };
    const shortest = () => long.indexOf(Math.min(...long));
    const rowOf = (cell: HTMLElement) =>
      leads(cell)
        ? 0
        : Math.min(kept.get(cell.dataset.needCell ?? "") ?? 0, Math.max(0, count - spans(cell)));
    const known = (cell: HTMLElement) => {
      const row = kept.get(cell.dataset.needCell ?? "");
      return row !== undefined && row < count;
    };
    for (const cell of cells) if (known(cell)) add(cell, rowOf(cell), 1);
    for (const cell of cells) {
      if (known(cell)) continue;
      kept.set(cell.dataset.needCell ?? "", spans(cell) > 1 || leads(cell) ? 0 : shortest());
      add(cell, rowOf(cell), 1);
    }
    // Every column fills from the top: a row is never longer than the one over it, nor shorter
    // by more than one. The last tile of the longer row moves; nothing else does.
    for (const _ of cells) {
      const row = long.findIndex(
        (many, at) =>
          many > (long[at - 1] ?? Number.POSITIVE_INFINITY) || many > Math.min(...long) + 1,
      );
      const to = shortest();
      const last =
        row < 0 || row === to
          ? undefined
          : [...cells]
              .reverse()
              .find((cell) => cell.dataset.open === undefined && rowOf(cell) === row);
      if (!last) break;
      add(last, row, -1);
      kept.set(last.dataset.needCell ?? "", to);
      add(last, to, 1);
    }
    for (const cell of cells) cell.style.setProperty("--row", String(rowOf(cell) + 1));
    tuck(cells, count, left);
  }
}

/** The tiles in the row the open card reaches into take what it leaves of it. */
function tuck(cells: readonly HTMLElement[], count: number, left: number) {
  const card = cells.find(
    (cell) => cell.dataset.spills !== undefined && cell.dataset.open !== undefined,
  );
  for (const cell of cells)
    if (cell.dataset.short !== undefined) {
      delete cell.dataset.short;
      cell.style.removeProperty("--short");
    }
  if (!card) return;
  const first = Number(card.style.getPropertyValue("--row"));
  const after = first + (Number(card.style.getPropertyValue("--span")) || 1);
  // Down into the row under it, or, from the last row, up into the one over it.
  const up = after > count;
  card.dataset.reaches = up ? "up" : "down";
  const row = up ? first - 1 : after;
  const from = card.offsetLeft;
  for (const cell of cells) {
    if (Number(cell.style.getPropertyValue("--row")) !== row || cell === card) continue;
    if (cell.offsetLeft < from || cell.offsetLeft >= from + card.offsetWidth) continue;
    cell.style.setProperty("--short", `${left}px`);
    cell.dataset.short = [up ? "up" : "down", left < LIES_PX && "lies", left < SLIM_PX && "slim"]
      .filter(Boolean)
      .join(" ");
  }
}

/** The heights of a grid's own rows, never one a thing out of place has made; none where nothing is
 * laid out. */
export function tracksOf(grid: HTMLElement): readonly number[] {
  const style = getComputedStyle(grid);
  const rows = Number(style.getPropertyValue("--rows")) || 2;
  return style.gridTemplateRows
    .split(" ")
    .map(Number.parseFloat)
    .filter((row) => row > 0)
    .slice(0, rows);
}
