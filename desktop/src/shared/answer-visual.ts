// Atlas's own small visual on an answer (FIX-SPEC-PILL P23, as reconciled with the 2026-10-20
// rulings): the catalog's showing lane, kept in shared code so the capsule and, later, the chat
// draw one thing from one field. Three shapes, looked at and not worked. Never trusted as it
// arrives: `answerVisualOf` holds each to its bounds and drops one outside them whole, so the
// words stand and no broken drawing ever shows. The engine's field (engine ask 43) is not in the
// contract yet; main reads it through compose/engine-fields.ts.

export type AnswerVisual =
  | {
      kind: "figure";
      label: string;
      value: string;
      change?: { text: string; direction: "up" | "down" | "flat" };
    }
  | { kind: "table"; columns: string[]; rows: string[][] }
  | {
      kind: "chart";
      form: "line" | "bars";
      label: string;
      unit?: string;
      points: { label: string; value: number }[];
    };

const LABEL_MOST = 40;
const CELL_MOST = 24;
const VALUE_MOST = 16;

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);
const text = (value: unknown, most: number): string | null =>
  typeof value === "string" && value.trim() ? value.slice(0, most) : null;

/** The visual as the capsule may draw it, or null: one visual; a table of 1 to 4 columns and 1 to
 * 6 rows; a chart of 2 to 24 finite points; labels cut at 40, cells at 24, a figure's value at 16. */
export function answerVisualOf(raw: unknown): AnswerVisual | null {
  if (!isRecord(raw)) return null;
  if (raw["kind"] === "figure") {
    const label = text(raw["label"], LABEL_MOST);
    const value = text(raw["value"], VALUE_MOST);
    if (!label || !value) return null;
    const change = raw["change"];
    const direction = isRecord(change) ? change["direction"] : undefined;
    const changeText = isRecord(change) ? text(change["text"], LABEL_MOST) : null;
    return {
      kind: "figure",
      label,
      value,
      ...(changeText &&
        (direction === "up" || direction === "down" || direction === "flat") && {
          change: { text: changeText, direction },
        }),
    };
  }
  if (raw["kind"] === "table") {
    const columns = raw["columns"];
    const rows = raw["rows"];
    if (!Array.isArray(columns) || !Array.isArray(rows)) return null;
    if (columns.length < 1 || columns.length > 4 || rows.length < 1 || rows.length > 6) return null;
    const heads: string[] = [];
    for (const column of columns) {
      const head = text(column, CELL_MOST);
      if (head === null) return null;
      heads.push(head);
    }
    const cells: string[][] = [];
    for (const row of rows) {
      if (!Array.isArray(row) || row.length > columns.length) return null;
      cells.push(row.map((cell) => (typeof cell === "string" ? cell.slice(0, CELL_MOST) : "")));
    }
    return { kind: "table", columns: heads, rows: cells };
  }
  if (raw["kind"] === "chart") {
    const form = raw["form"];
    const label = text(raw["label"], LABEL_MOST);
    const points = raw["points"];
    if ((form !== "line" && form !== "bars") || !label || !Array.isArray(points)) return null;
    if (points.length < 2 || points.length > 24) return null;
    const kept: { label: string; value: number }[] = [];
    for (const point of points) {
      if (!isRecord(point)) return null;
      const value = point["value"];
      if (typeof value !== "number" || !Number.isFinite(value)) return null;
      kept.push({ label: text(point["label"], CELL_MOST) ?? "", value });
    }
    const unit = text(raw["unit"], VALUE_MOST);
    return { kind: "chart", form, label, ...(unit && { unit }), points: kept };
  }
  return null;
}

/** Where a value sits on a chart `height` tall (0 at the top): the axis always includes zero, so a
 * small change is never drawn as a cliff. */
export function chartScale(values: readonly number[], height: number): (value: number) => number {
  const top = Math.max(0, ...values);
  const bottom = Math.min(0, ...values);
  const span = top - bottom || 1;
  return (value) => height - ((value - bottom) / span) * height;
}
