// A table: columns, rows of text, toned text or any block, one emphasised column, and each
// column's alignment (numbers to the end on their own).
import type { ReactNode } from "react";
import { placed } from "./place";
import type { Tone } from "./text";

/** Text, toned text, or a block (an `Avatar`, a `Status`). */
export type TableCell = string | { text: string; tone?: Tone } | ReactNode;
export type Align = "auto" | "start" | "end";

const NUMBER = /^[-+−]?[$€£¥]?[\d.,]+\s*[%kKmMbB]?$/;

function textOf(cell: TableCell | undefined): string | undefined {
  if (typeof cell === "string") return cell;
  if (typeof cell === "number") return String(cell);
  return undefined;
}

const isToned = (cell: TableCell | undefined): cell is { text: string; tone?: Tone } =>
  typeof cell === "object" && cell !== null && "text" in cell && typeof cell.text === "string";

export function Table(props: {
  columns: string[];
  rows: TableCell[][];
  /** The column, counted from 0, whose figures matter most. */
  emphasis?: number;
  align?: Align[];
}): ReactNode {
  const alignOf = (column: number): "start" | "end" => {
    const asked = props.align?.[column] ?? "auto";
    if (asked !== "auto") return asked;
    const texts = props.rows.map((row) => textOf(row[column])).filter((t) => t !== undefined);
    return texts.length > 0 && texts.every((t) => NUMBER.test(t.trim())) ? "end" : "start";
  };
  return (
    <div className="ac-table-wrap" {...placed(props)}>
      <table className="ac-table">
        <thead>
          <tr>
            {props.columns.map((column, index) => (
              <th key={index} data-align={alignOf(index)}>
                {column}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {props.rows.map((row, rowIndex) => (
            <tr key={rowIndex} data-canvas-row={rowIndex}>
              {props.columns.map((_, column) => {
                const cell = row[column];
                const tone = isToned(cell) ? cell.tone : undefined;
                return (
                  <td
                    key={column}
                    data-align={alignOf(column)}
                    data-emphasis={props.emphasis === column}
                    className={tone ? `ac-tone-${tone}` : undefined}
                  >
                    {isToned(cell) ? cell.text : cell}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
