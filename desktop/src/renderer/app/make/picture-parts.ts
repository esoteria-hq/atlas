// The named parts of a picture Atlas drew in code, and which of them is under a point.
import { queryOptions } from "@tanstack/react-query";
import type { PictureParts } from "../../../contract/generated";
import type { EngineClient } from "../../api";

export const picturePartsQuery = (engine: EngineClient, id: string) =>
  queryOptions({
    queryKey: ["picture-parts", id],
    queryFn: async () => (await engine.request("artifact.picture_parts", { id })).parts,
    // A kept picture never changes: a change to it is another file.
    staleTime: Infinity,
  });

/** A place in a picture, as shares of its width and height. */
export interface Spot {
  readonly x: number;
  readonly y: number;
}

/** Each cell's part, row by row: its place in `names` counted from one, or 0 for nothing named. */
export function cellsOf({ runs }: Pick<PictureParts, "runs">): number[] {
  const cells: number[] = [];
  for (let at = 0; at + 1 < runs.length; at += 2)
    for (let left = runs[at + 1] ?? 0; left > 0; left--) cells.push(runs[at] ?? 0);
  return cells;
}

const cellAt = (size: number, share: number) =>
  Math.min(size - 1, Math.max(0, Math.floor(share * size)));

/** The part under a spot: its place in `names` counted from one, or 0. */
export function partAt(parts: PictureParts, cells: readonly number[], { x, y }: Spot): number {
  return cells[cellAt(parts.rows, y) * parts.columns + cellAt(parts.columns, x)] ?? 0;
}

/** A part with every piece of it: a boy is his T-shirt and legs too. */
export function wholeOf(parts: PictureParts, part: number): ReadonlySet<number> {
  const whole = new Set([part]);
  // A piece is named after what it is a piece of, so one pass finds pieces of pieces.
  parts.within.forEach((of, place) => {
    if (whole.has(of)) whole.add(place + 1);
  });
  return whole;
}

/** The parts as a person would list them: whole things first, the nearest first, then pieces. */
export function frontFirst({ names, within }: Pick<PictureParts, "names" | "within">): number[] {
  const places = names.map((_, place) => place + 1).reverse();
  return [
    ...places.filter((part) => !within[part - 1]),
    ...places.filter((part) => within[part - 1]),
  ];
}

/** Somewhere on the part, near its middle, for a comment made without pointing at it; null for a
 * part nothing of which shows. */
export function spotOn(
  cells: readonly number[],
  { columns, rows }: Pick<PictureParts, "columns" | "rows">,
  part: ReadonlySet<number>,
): Spot | null {
  const on = cells.flatMap((cell, at) =>
    part.has(cell) ? [{ column: at % columns, row: Math.floor(at / columns) }] : [],
  );
  if (!on.length) return null;
  const middle = {
    column: on.reduce((sum, one) => sum + one.column, 0) / on.length,
    row: on.reduce((sum, one) => sum + one.row, 0) / on.length,
  };
  const away = (one: { column: number; row: number }) =>
    (one.column - middle.column) ** 2 + (one.row - middle.row) ** 2;
  const nearest = on.reduce((best, one) => (away(one) < away(best) ? one : best));
  return { x: (nearest.column + 0.5) / columns, y: (nearest.row + 0.5) / rows };
}
