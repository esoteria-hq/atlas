// A spreadsheet as a sheet grid, the way Google Sheets shows one: lettered columns and numbered
// rows that stay put while it scrolls, numbers to the right, and a tab for each sheet along the
// foot when there are several. A workbook's sheets come from the engine (`artifact.sheets`); a CSV
// or TSV is one sheet, its first row the grid's first row.
import { useState } from "react";
import type { Sheet } from "../../api/files";
import { Tabs } from "../../components/page";

/** A column's letters, as a spreadsheet names it: 0 is A, 25 is Z, 26 is AA. */
export function columnLetters(column: number): string {
  let letters = "";
  for (let n = column + 1; n > 0; n = Math.floor((n - 1) / 26)) {
    letters = String.fromCharCode(65 + ((n - 1) % 26)) + letters;
  }
  return letters;
}

/** A cell that reads as a number (a sign, a currency mark, thousands commas, a percent). */
const isNumber = (cell: string) => /^[-+]?[$€£¥]?(?=\.?\d)[\d,]*(\.\d+)?%?$/.test(cell.trim());

export function SheetGrid({ sheets }: { sheets: Sheet[] }) {
  const [picked, setPicked] = useState(0);
  const sheet = sheets[Math.min(picked, sheets.length - 1)];
  if (!sheet) return <p className="m-0 text-meta text-ink-3">This file has no sheets.</p>;
  const width = sheet.rows.reduce((most, row) => Math.max(most, row.length), 1);
  const columns = Array.from({ length: width }, (_, c) => c);
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <div className="max-h-[75vh] overflow-auto rounded-paper bg-paper-2 shadow-lift">
        <table
          aria-label={sheet.name}
          className="w-max min-w-full border-separate border-spacing-0 text-meta tabular-nums"
        >
          <thead>
            <tr>
              <td className="sticky top-0 left-0 z-20 border-r border-b border-hair bg-paper-3" />
              {columns.map((c) => (
                <th
                  key={c}
                  scope="col"
                  className="sticky top-0 z-10 min-w-16 border-r border-b border-hair bg-paper-3 px-3 py-1 text-center font-normal text-ink-3"
                >
                  {columnLetters(c)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {sheet.rows.map((row, r) => (
              <tr key={r}>
                <th
                  scope="row"
                  className="sticky left-0 z-10 border-r border-b border-hair bg-paper-3 px-2 py-1 text-right font-normal text-ink-3"
                >
                  {r + 1}
                </th>
                {columns.map((c) => {
                  const cell = row[c] ?? "";
                  return (
                    <td
                      key={c}
                      className={
                        "border-r border-b border-hair-2 px-3 py-1 " +
                        (isNumber(cell) ? "text-right" : "")
                      }
                    >
                      {/* A table cell ignores a width cap; a long value ends in … inside a box. */}
                      <div className="max-w-[24rem] truncate whitespace-nowrap">{cell}</div>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {sheet.truncated && (
        <p className="m-0 text-faint text-ink-3">
          Showing the first {sheet.rows.length.toLocaleString("en-US")} rows and {width} columns of
          this sheet. Download it for the rest.
        </p>
      )}
      {sheets.length > 1 && (
        <Tabs
          label="Sheets"
          tabs={sheets.map((s, i) => ({ key: String(i), label: s.name }))}
          current={String(Math.min(picked, sheets.length - 1))}
          onPick={(key) => setPicked(Number(key))}
        />
      )}
    </div>
  );
}
