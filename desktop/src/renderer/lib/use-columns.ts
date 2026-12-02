// How many tiles one row of a shelf holds (A-R15): the grid's own column count, read from its
// computed `grid-template-columns` and read again whenever the grid's width changes. 4 where the
// layout is unknown (no element yet, or a layout that answers no tracks, as in a test's DOM).
import { type RefObject, useEffect, useState } from "react";

/** The columns where nothing can be measured: 1280 px, the size the page is drawn for first. */
export const COLUMNS_UNKNOWN = 4;

/** The tracks a `grid-template-columns` value lists ("200px 200px 200px" is 3); 0 for none. */
export function tracksOf(template: string): number {
  const value = template.trim();
  if (!value || value === "none") return 0;
  return value.split(/\s+(?![^(]*\))/).length;
}

/** The grid's column count, and the ref to put on the grid (a callback, so a grid drawn later, once
 * its shelf has tiles, is measured too). */
export function useColumns(): [ref: (element: HTMLElement | null) => void, columns: number] {
  const [element, setElement] = useState<HTMLElement | null>(null);
  const [columns, setColumns] = useState(COLUMNS_UNKNOWN);
  useEffect(() => {
    if (!element) return;
    const measure = () => {
      const tracks = tracksOf(getComputedStyle(element).gridTemplateColumns);
      setColumns(tracks > 0 ? tracks : COLUMNS_UNKNOWN);
    };
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(measure);
    watch.observe(element);
    return () => watch.disconnect();
  }, [element]);
  return [setElement, columns];
}

/** Where layout is unknown (a test), a row of `Start something` holds four tiles. */
const UNKNOWN_COLUMNS = 4;

/** How many columns `grid`'s template holds now, watched as it resizes. */
export function useGridColumns(grid: RefObject<HTMLElement | null>): number {
  const [columns, setColumns] = useState(UNKNOWN_COLUMNS);
  useEffect(() => {
    const el = grid.current;
    if (!el) return;
    const read = () => {
      const template = getComputedStyle(el).gridTemplateColumns;
      const n = template && template !== "none" ? template.trim().split(/\s+/).length : 0;
      setColumns(n > 0 ? n : UNKNOWN_COLUMNS);
    };
    read();
    if (typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(read);
    watch.observe(el);
    return () => watch.disconnect();
  }, [grid]);
  return columns;
}
