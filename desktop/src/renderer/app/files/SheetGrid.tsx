// A spreadsheet as a sheet grid: lettered columns, numbered rows, row virtualization, and copy.
import type {
  ClipboardEvent,
  KeyboardEvent,
  MouseEvent,
  ReactElement,
  RefObject,
  UIEvent,
} from "react";
import { useRef, useState } from "react";
import type { Sheet } from "../../api/files";
import { Icon } from "../../components/icon";
import { Tabs } from "../../components/page";
import { Button } from "../../components/ui/button";
import { writeRichClipboard } from "../../lib/rich-copy";
import { useTimer } from "../../lib/timers";

export const VIRTUALIZE_SHEET_ROWS = 100;
const ROW_HEIGHT = 28;
const DEFAULT_VIEWPORT_HEIGHT = 600;
const ROW_OVERSCAN = 15;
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

function rowWindow(
  scrollTop: number,
  viewportHeight: number,
  totalRows: number,
): { start: number; end: number } {
  if (totalRows <= VIRTUALIZE_SHEET_ROWS) return { start: 0, end: totalRows };
  const first = Math.floor(Math.max(0, scrollTop) / ROW_HEIGHT);
  const visible = Math.ceil(Math.max(ROW_HEIGHT, viewportHeight) / ROW_HEIGHT);
  return {
    start: Math.max(0, first - ROW_OVERSCAN),
    end: Math.min(totalRows, first + visible + ROW_OVERSCAN),
  };
}

function useRowWindow(sheet: Sheet) {
  const totalRows = sheet.rows.length;
  const gridRef = useRef<HTMLDivElement | null>(null);
  const [trackedSheet, setTrackedSheet] = useState(sheet);
  const [scrollTop, setScrollTop] = useState(0);
  const [viewportHeight, setViewportHeight] = useState(DEFAULT_VIEWPORT_HEIGHT);

  if (trackedSheet !== sheet) {
    setTrackedSheet(sheet);
    setScrollTop(0);
  }

  const range = rowWindow(scrollTop, viewportHeight, totalRows);

  const attachGrid = (element: HTMLDivElement | null) => {
    gridRef.current = element;
    const height = element?.clientHeight ?? 0;
    if (height > 0 && height !== viewportHeight) setViewportHeight(height);
  };

  const onScroll = (event: UIEvent<HTMLDivElement>) => {
    const el = event.currentTarget;
    const nextHeight = el.clientHeight > 0 ? el.clientHeight : viewportHeight;
    const nextRange = rowWindow(el.scrollTop, nextHeight, totalRows);
    if (nextRange.start !== range.start || nextRange.end !== range.end) {
      setScrollTop(el.scrollTop);
    }
    if (nextHeight !== viewportHeight) setViewportHeight(nextHeight);
  };

  return {
    gridRef,
    start: range.start,
    end: range.end,
    topPad: range.start * ROW_HEIGHT,
    bottomPad: (totalRows - range.end) * ROW_HEIGHT,
    attachGrid,
    onScroll,
  };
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

function SheetRow({
  rowIndex,
  row,
  columns,
  rowSelected,
  boundsLeft,
  boundsRight,
  activeCol,
  onCellMouseDown,
  onCellMouseEnter,
}: {
  rowIndex: number;
  row: string[];
  columns: number[];
  rowSelected: boolean;
  boundsLeft: number;
  boundsRight: number;
  activeCol: number;
  onCellMouseDown: (row: number, col: number, event: MouseEvent<HTMLTableCellElement>) => void;
  onCellMouseEnter: (row: number, col: number) => void;
}) {
  return (
    <tr data-row={rowIndex} aria-rowindex={rowIndex + 2} className="h-7">
      <th
        scope="row"
        className={
          "sticky left-0 z-10 border-r border-b border-hair px-2 py-1 text-right " +
          (rowSelected ? "bg-well font-medium text-ink" : "bg-paper-3 font-normal text-ink-3")
        }
      >
        {rowIndex + 1}
      </th>
      {columns.map((c) => {
        const cell = row[c] ?? "";
        const selected = rowSelected && c >= boundsLeft && c <= boundsRight;
        const active = activeCol === c;
        const tone = active
          ? "bg-well outline-1 -outline-offset-1 outline-ink"
          : selected
            ? "bg-paper-3"
            : "";
        return (
          <td
            key={c}
            data-row={rowIndex}
            data-col={c}
            data-selected={selected ? "true" : undefined}
            data-active={active ? "true" : undefined}
            aria-selected={selected || undefined}
            onMouseDown={(event) => onCellMouseDown(rowIndex, c, event)}
            onMouseEnter={() => onCellMouseEnter(rowIndex, c)}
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
}

function SheetRows({
  rows,
  start,
  end,
  topPad,
  bottomPad,
  columns,
  bounds,
  focus,
  onCellMouseDown,
  onCellMouseEnter,
}: {
  rows: string[][];
  start: number;
  end: number;
  topPad: number;
  bottomPad: number;
  columns: number[];
  bounds: SelectionBounds | null;
  focus: CellPos | null;
  onCellMouseDown: (row: number, col: number, event: MouseEvent<HTMLTableCellElement>) => void;
  onCellMouseEnter: (row: number, col: number) => void;
}) {
  const visible: ReactElement[] = [];
  for (let r = start; r < end; r++) {
    const row = rows[r];
    if (!row) continue;
    const rowSelected = bounds !== null && r >= bounds.top && r <= bounds.bottom;
    visible.push(
      <SheetRow
        key={r}
        rowIndex={r}
        row={row}
        columns={columns}
        rowSelected={rowSelected}
        boundsLeft={rowSelected && bounds ? bounds.left : -1}
        boundsRight={rowSelected && bounds ? bounds.right : -1}
        activeCol={focus?.row === r ? focus.col : -1}
        onCellMouseDown={onCellMouseDown}
        onCellMouseEnter={onCellMouseEnter}
      />,
    );
  }
  return (
    <tbody>
      {topPad > 0 && (
        <tr aria-hidden="true" data-spacer="top">
          <td colSpan={columns.length + 1} style={{ height: topPad }} className="p-0" />
        </tr>
      )}
      {visible}
      {bottomPad > 0 && (
        <tr aria-hidden="true" data-spacer="bottom">
          <td colSpan={columns.length + 1} style={{ height: bottomPad }} className="p-0" />
        </tr>
      )}
    </tbody>
  );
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
    if (event.shiftKey) {
      setSelection((cur) =>
        cur
          ? { anchor: cur.anchor, focus: { row, col } }
          : { anchor: { row, col }, focus: { row, col } },
      );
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
  const { gridRef, start, end, topPad, bottomPad, attachGrid, onScroll } = useRowWindow(sheet);
  const sel = useSheetSelection(sheet, totalRows, width, gridRef);
  const summary = sel.bounds ? summarizeSelection(sheet.rows, sel.bounds) : null;

  return (
    <>
      {summary && <SelectionBar summary={summary} copied={sel.copied} onCopy={sel.copySelection} />}
      <div
        ref={attachGrid}
        tabIndex={0}
        onScroll={onScroll}
        onKeyDown={sel.onKeyDown}
        onCopy={sel.onCopyEvent}
        className="max-h-[75vh] overflow-auto rounded-paper bg-paper-2 shadow-lift outline-none focus-visible:ring-1 focus-visible:ring-ink"
      >
        <table
          aria-label={sheet.name}
          aria-rowcount={totalRows + 1}
          className="w-max min-w-full border-separate border-spacing-0 select-none text-meta tabular-nums"
        >
          <SheetHeader columns={columns} bounds={sel.bounds} />
          <SheetRows
            rows={sheet.rows}
            start={start}
            end={end}
            topPad={topPad}
            bottomPad={bottomPad}
            columns={columns}
            bounds={sel.bounds}
            focus={sel.focus}
            onCellMouseDown={sel.onCellMouseDown}
            onCellMouseEnter={sel.onCellMouseEnter}
          />
        </table>
      </div>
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
      <SheetTable key={current} sheet={sheet} />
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
