// A spreadsheet as a sheet grid: lettered columns, numbered rows, progressive streaming, and copy.
import type { ClipboardEvent, KeyboardEvent, MouseEvent, RefObject } from "react";
import { useRef, useState, useSyncExternalStore } from "react";
import type { Sheet } from "../../api/files";
import { Icon } from "../../components/icon";
import { Tabs } from "../../components/page";
import { Button } from "../../components/ui/button";
import { writeRichClipboard } from "../../lib/rich-copy";
import { type Cancel, nextFrame, useTimer } from "../../lib/timers";

export const INITIAL_SHEET_ROWS = 200;
const SHEET_ROW_CHUNK = 400;
const COPIED_MS = 1_500;

type CellPos = { row: number; col: number };
type CellRange = { anchor: CellPos; focus: CellPos };
type SelectionBounds = { top: number; bottom: number; left: number; right: number };
type SelectionSummary = {
  ref: string;
  count: number;
  numericCount: number;
  sum: number;
};

const ARROW_DELTAS: Record<string, CellPos> = {
  ArrowUp: { row: -1, col: 0 },
  ArrowDown: { row: 1, col: 0 },
  ArrowLeft: { row: 0, col: -1 },
  ArrowRight: { row: 0, col: 1 },
};

/** A column's letters, as a spreadsheet names it: 0 is A, 25 is Z, 26 is AA. */
export function columnLetters(column: number): string {
  let letters = "";
  for (let n = column + 1; n > 0; n = Math.floor((n - 1) / 26)) {
    letters = String.fromCharCode(65 + ((n - 1) % 26)) + letters;
  }
  return letters;
}

const isNumber = (cell: string) => /^[-+]?[$€£¥]?(?=\.?\d)[\d,]*(\.\d+)?%?$/.test(cell.trim());

function boundsOf(range: CellRange): SelectionBounds {
  return {
    top: Math.min(range.anchor.row, range.focus.row),
    bottom: Math.max(range.anchor.row, range.focus.row),
    left: Math.min(range.anchor.col, range.focus.col),
    right: Math.max(range.anchor.col, range.focus.col),
  };
}

export function rangeRef(bounds: SelectionBounds): string {
  const start = `${columnLetters(bounds.left)}${bounds.top + 1}`;
  if (bounds.top === bounds.bottom && bounds.left === bounds.right) return start;
  return `${start}:${columnLetters(bounds.right)}${bounds.bottom + 1}`;
}

export function parseNumericCell(cell: string): number | null {
  const trimmed = cell.trim();
  if (!isNumber(trimmed)) return null;
  const percent = trimmed.endsWith("%");
  const parsed = Number(trimmed.replace(/[$€£¥,%]/g, ""));
  if (!Number.isFinite(parsed)) return null;
  return percent ? parsed / 100 : parsed;
}

export function summarizeSelection(rows: string[][], bounds: SelectionBounds): SelectionSummary {
  let numericCount = 0;
  let sum = 0;
  for (let r = bounds.top; r <= bounds.bottom; r++) {
    const row = rows[r];
    for (let c = bounds.left; c <= bounds.right; c++) {
      const numeric = parseNumericCell(row?.[c] ?? "");
      if (numeric !== null) {
        numericCount++;
        sum += numeric;
      }
    }
  }
  const count = (bounds.bottom - bounds.top + 1) * (bounds.right - bounds.left + 1);
  return { ref: rangeRef(bounds), count, numericCount, sum };
}

export function selectionToTsv(rows: string[][], bounds: SelectionBounds): string {
  const lines: string[] = [];
  for (let r = bounds.top; r <= bounds.bottom; r++) {
    const row = rows[r];
    const values: string[] = [];
    for (let c = bounds.left; c <= bounds.right; c++) {
      values.push(row?.[c] ?? "");
    }
    lines.push(values.join("\t"));
  }
  return lines.join("\n");
}

function formatSum(value: number): string {
  const normalized = Object.is(value, -0) ? 0 : value;
  return normalized.toLocaleString("en-US", { maximumFractionDigits: 6 });
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

function isInBounds(bounds: SelectionBounds | null, row: number, col: number): boolean {
  if (!bounds) return false;
  return row >= bounds.top && row <= bounds.bottom && col >= bounds.left && col <= bounds.right;
}

function nextSelectionForArrow(
  selection: CellRange | null,
  delta: CellPos,
  extend: boolean,
  maxRow: number,
  maxCol: number,
): CellRange {
  if (!selection) {
    const start = { row: 0, col: 0 };
    return { anchor: start, focus: start };
  }
  const next: CellPos = {
    row: clamp(selection.focus.row + delta.row, 0, maxRow),
    col: clamp(selection.focus.col + delta.col, 0, maxCol),
  };
  return { anchor: extend ? selection.anchor : next, focus: next };
}

class ProgressiveRowStream {
  private shown: number;
  private readonly total: number;
  private cancel: Cancel | null = null;
  private listeners = new Set<() => void>();

  constructor(total: number) {
    this.total = total;
    this.shown = Math.min(INITIAL_SHEET_ROWS, total);
  }

  getSnapshot = (): number => this.shown;

  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    this.schedule();
    return () => {
      this.listeners.delete(listener);
      if (this.listeners.size === 0) {
        this.cancel?.();
        this.cancel = null;
      }
    };
  };

  private schedule(): void {
    if (this.cancel !== null || this.shown >= this.total) return;
    this.cancel = nextFrame(() => {
      this.cancel = null;
      this.shown = Math.min(this.total, this.shown + SHEET_ROW_CHUNK);
      for (const listener of this.listeners) listener();
      this.schedule();
    });
  }
}

function useProgressiveRowCount(sheet: Sheet): number {
  const [state, setState] = useState(() => ({
    sheet,
    stream: new ProgressiveRowStream(sheet.rows.length),
  }));
  if (state.sheet !== sheet) {
    setState({ sheet, stream: new ProgressiveRowStream(sheet.rows.length) });
  }
  return useSyncExternalStore(
    state.stream.subscribe,
    state.stream.getSnapshot,
    state.stream.getSnapshot,
  );
}

function SelectionBar({
  summary,
  copied,
  onCopy,
}: {
  summary: SelectionSummary;
  copied: boolean;
  onCopy: () => void;
}) {
  const cellLabel = summary.count === 1 ? "cell" : "cells";
  return (
    <div
      role="status"
      aria-label="Selection summary"
      className="flex flex-wrap items-center justify-between gap-2 rounded-paper border border-hair bg-paper-3 px-3 py-1 text-faint text-ink-3 tabular-nums"
    >
      <div className="flex flex-wrap items-center gap-3">
        <span className="font-medium text-ink">{summary.ref}</span>
        <span>
          {summary.count.toLocaleString("en-US")} {cellLabel}
        </span>
        {summary.numericCount > 0 && <span>Sum {formatSum(summary.sum)}</span>}
      </div>
      <Button type="button" variant="faint" size="sm" onClick={onCopy}>
        <Icon name={copied ? "check" : "copy"} size="xs" />
        {copied ? "Copied" : "Copy"}
      </Button>
    </div>
  );
}

function SheetHeader({ columns, bounds }: { columns: number[]; bounds: SelectionBounds | null }) {
  return (
    <thead>
      <tr>
        <td className="sticky top-0 left-0 z-20 border-r border-b border-hair bg-paper-3" />
        {columns.map((c) => {
          const colSelected = bounds !== null && c >= bounds.left && c <= bounds.right;
          return (
            <th
              key={c}
              scope="col"
              className={
                "sticky top-0 z-10 min-w-16 border-r border-b border-hair px-3 py-1 text-center " +
                (colSelected ? "bg-well font-medium text-ink" : "bg-paper-3 font-normal text-ink-3")
              }
            >
              {columnLetters(c)}
            </th>
          );
        })}
      </tr>
    </thead>
  );
}

function SheetRows({
  rows,
  columns,
  bounds,
  focus,
  onCellMouseDown,
  onCellMouseEnter,
}: {
  rows: string[][];
  columns: number[];
  bounds: SelectionBounds | null;
  focus: CellPos | null;
  onCellMouseDown: (row: number, col: number, event: MouseEvent<HTMLTableCellElement>) => void;
  onCellMouseEnter: (row: number, col: number) => void;
}) {
  return (
    <tbody>
      {rows.map((row, r) => {
        const rowSelected = bounds !== null && r >= bounds.top && r <= bounds.bottom;
        return (
          <tr key={r}>
            <th
              scope="row"
              className={
                "sticky left-0 z-10 border-r border-b border-hair px-2 py-1 text-right " +
                (rowSelected ? "bg-well font-medium text-ink" : "bg-paper-3 font-normal text-ink-3")
              }
            >
              {r + 1}
            </th>
            {columns.map((c) => {
              const cell = row[c] ?? "";
              const selected = isInBounds(bounds, r, c);
              const active = focus !== null && focus.row === r && focus.col === c;
              const tone = active
                ? "bg-well outline-1 -outline-offset-1 outline-ink"
                : selected
                  ? "bg-paper-3"
                  : "";
              return (
                <td
                  key={c}
                  data-row={r}
                  data-col={c}
                  data-selected={selected ? "true" : undefined}
                  data-active={active ? "true" : undefined}
                  aria-selected={selected || undefined}
                  onMouseDown={(event) => onCellMouseDown(r, c, event)}
                  onMouseEnter={() => onCellMouseEnter(r, c)}
                  className={
                    "cursor-cell border-r border-b border-hair-2 px-3 py-1 " +
                    (isNumber(cell) ? "text-right " : "") +
                    tone
                  }
                >
                  {/* A table cell ignores a width cap; a long value ends in … inside a box. */}
                  <div className="max-w-[24rem] truncate whitespace-nowrap">{cell}</div>
                </td>
              );
            })}
          </tr>
        );
      })}
    </tbody>
  );
}

function scrollCellIntoView(grid: HTMLDivElement | null, pos: CellPos): void {
  const cell = grid?.querySelector<HTMLElement>(`td[data-row="${pos.row}"][data-col="${pos.col}"]`);
  cell?.scrollIntoView?.({ block: "nearest", inline: "nearest" });
}

function handleGridKeyDown(
  event: KeyboardEvent<HTMLDivElement>,
  ctx: {
    selection: CellRange | null;
    bounds: SelectionBounds | null;
    shownRowsLength: number;
    width: number;
    grid: HTMLDivElement | null;
    setSelection: (next: CellRange | null) => void;
    copySelection: () => void;
  },
): void {
  const delta = ARROW_DELTAS[event.key];
  if (delta && ctx.shownRowsLength > 0) {
    event.preventDefault();
    const next = nextSelectionForArrow(
      ctx.selection,
      delta,
      event.shiftKey,
      ctx.shownRowsLength - 1,
      ctx.width - 1,
    );
    ctx.setSelection(next);
    scrollCellIntoView(ctx.grid, next.focus);
    return;
  }
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "c" && ctx.bounds) {
    event.preventDefault();
    ctx.copySelection();
    return;
  }
  if (event.key === "Escape" && ctx.selection) {
    event.preventDefault();
    ctx.setSelection(null);
  }
}

function useSheetSelection(
  sheet: Sheet,
  shownRowsLength: number,
  width: number,
  gridRef: RefObject<HTMLDivElement | null>,
) {
  const [trackedSheet, setTrackedSheet] = useState(sheet);
  const [selection, setSelection] = useState<CellRange | null>(null);
  const [copied, setCopied] = useState(false);

  const copiedTimer = useTimer();
  const dragging = useRef(false);

  if (trackedSheet !== sheet) {
    setTrackedSheet(sheet);
    setSelection(null);
    setCopied(false);
  }

  const bounds = selection ? boundsOf(selection) : null;

  const flashCopied = () => {
    setCopied(true);
    copiedTimer.start(COPIED_MS, () => setCopied(false));
  };

  const copySelection = () => {
    if (!bounds) return;
    void writeRichClipboard({ text: selectionToTsv(sheet.rows, bounds) }).then((ok) => {
      if (ok) flashCopied();
    });
  };

  const onCellMouseDown = (row: number, col: number, event: MouseEvent<HTMLTableCellElement>) => {
    if (event.button !== 0) return;
    event.preventDefault();
    gridRef.current?.focus({ preventScroll: true });
    if (event.shiftKey && selection) {
      setSelection({ anchor: selection.anchor, focus: { row, col } });
      return;
    }
    dragging.current = true;
    window.addEventListener(
      "mouseup",
      () => {
        dragging.current = false;
      },
      { once: true },
    );
    setSelection({ anchor: { row, col }, focus: { row, col } });
  };

  const onCellMouseEnter = (row: number, col: number) => {
    if (!dragging.current) return;
    setSelection((cur) => (cur ? { anchor: cur.anchor, focus: { row, col } } : cur));
  };

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) =>
    handleGridKeyDown(event, {
      selection,
      bounds,
      shownRowsLength,
      width,
      grid: gridRef.current,
      setSelection,
      copySelection,
    });

  const onCopyEvent = (event: ClipboardEvent<HTMLDivElement>) => {
    if (!bounds) return;
    event.preventDefault();
    event.clipboardData?.setData("text/plain", selectionToTsv(sheet.rows, bounds));
    flashCopied();
  };

  return {
    bounds,
    focus: selection?.focus ?? null,
    copied,
    copySelection,
    onCellMouseDown,
    onCellMouseEnter,
    onKeyDown,
    onCopyEvent,
  };
}

function SheetTable({ sheet }: { sheet: Sheet }) {
  const totalRows = sheet.rows.length;
  const width = sheet.rows.reduce((most, row) => Math.max(most, row.length), 1);
  const columns = Array.from({ length: width }, (_, c) => c);
  const shownCount = useProgressiveRowCount(sheet);
  const shownRows = shownCount === totalRows ? sheet.rows : sheet.rows.slice(0, shownCount);
  const streaming = shownCount < totalRows;
  const gridRef = useRef<HTMLDivElement>(null);
  const sel = useSheetSelection(sheet, shownRows.length, width, gridRef);
  const summary = sel.bounds ? summarizeSelection(sheet.rows, sel.bounds) : null;

  return (
    <>
      {summary && <SelectionBar summary={summary} copied={sel.copied} onCopy={sel.copySelection} />}
      <div
        ref={gridRef}
        tabIndex={0}
        onKeyDown={sel.onKeyDown}
        onCopy={sel.onCopyEvent}
        className="max-h-[75vh] overflow-auto rounded-paper bg-paper-2 shadow-lift outline-none focus-visible:ring-1 focus-visible:ring-ink"
      >
        <table
          aria-label={sheet.name}
          className="w-max min-w-full border-separate border-spacing-0 select-none text-meta tabular-nums"
        >
          <SheetHeader columns={columns} bounds={sel.bounds} />
          <SheetRows
            rows={shownRows}
            columns={columns}
            bounds={sel.bounds}
            focus={sel.focus}
            onCellMouseDown={sel.onCellMouseDown}
            onCellMouseEnter={sel.onCellMouseEnter}
          />
        </table>
      </div>
      {streaming && (
        <p role="status" className="m-0 text-faint text-ink-3 tabular-nums">
          Loading rows ({shownCount.toLocaleString("en-US")} of {totalRows.toLocaleString("en-US")})
        </p>
      )}
      {sheet.truncated && (
        <p className="m-0 text-faint text-ink-3">
          Showing the first {sheet.rows.length.toLocaleString("en-US")} rows and {width} columns of
          this sheet. Download it for the rest.
        </p>
      )}
    </>
  );
}

export function SheetGrid({ sheets }: { sheets: Sheet[] }) {
  const [picked, setPicked] = useState(0);
  const current = Math.min(picked, sheets.length - 1);
  const sheet = sheets[current];
  if (!sheet) return <p className="m-0 text-meta text-ink-3">This file has no sheets.</p>;
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <SheetTable sheet={sheet} />
      {sheets.length > 1 && (
        <Tabs
          label="Sheets"
          tabs={sheets.map((s, i) => ({ key: String(i), label: s.name }))}
          current={String(current)}
          onPick={(key) => setPicked(Number(key))}
        />
      )}
    </div>
  );
}
