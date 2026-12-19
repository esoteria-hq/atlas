// SheetGrid: row virtualization, range selection, keyboard navigation, and TSV copy.
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  SheetGrid,
  VIRTUALIZE_SHEET_ROWS,
  columnLetters,
  parseNumericCell,
  rangeRef,
  selectionToTsv,
  summarizeSelection,
} from "../../src/renderer/app/files/SheetGrid";
import { TableView } from "../../src/renderer/app/files/TextViews";

function must<T>(value: T | null | undefined, label: string): T {
  if (value == null) throw new Error(`Expected ${label}`);
  return value;
}

const SAMPLE_SHEET = {
  name: "Budget",
  rows: [
    ["Item", "Q1", "Q2"],
    ["Hosting", "$1,200.50", "800"],
    ["Support", "250", "-50.5"],
    ["Notes", "Pending", "N/A"],
  ],
  truncated: false,
};

afterEach(() => {
  vi.restoreAllMocks();
});

describe("SheetGrid helpers", () => {
  it("formats spreadsheet column letters and range references", () => {
    expect(columnLetters(0)).toBe("A");
    expect(columnLetters(25)).toBe("Z");
    expect(columnLetters(26)).toBe("AA");
    expect(rangeRef({ top: 1, bottom: 1, left: 1, right: 1 })).toBe("B2");
    expect(rangeRef({ top: 1, bottom: 3, left: 1, right: 3 })).toBe("B2:D4");
  });

  it("parses formatted numbers and serializes ranges as TSV", () => {
    expect(parseNumericCell("$1,200.50")).toBe(1200.5);
    expect(parseNumericCell("-50.5")).toBe(-50.5);
    expect(parseNumericCell("15%")).toBe(0.15);
    expect(parseNumericCell("Pending")).toBeNull();

    const bounds = { top: 1, bottom: 2, left: 0, right: 2 };
    expect(selectionToTsv(SAMPLE_SHEET.rows, bounds)).toBe(
      "Hosting\t$1,200.50\t800\nSupport\t250\t-50.5",
    );
    expect(summarizeSelection(SAMPLE_SHEET.rows, bounds)).toEqual({
      ref: "A2:C3",
      count: 6,
      numericCount: 4,
      sum: 2200,
    });
  });
});

describe("SheetGrid interactions", () => {
  it("renders small sheets immediately with no loading indicator", () => {
    render(<SheetGrid sheets={[SAMPLE_SHEET]} />);

    const table = screen.getByRole("table", { name: "Budget" });
    expect(table.querySelectorAll("tbody tr")).toHaveLength(4);
    expect(screen.queryByRole("status", { name: "Selection summary" })).not.toBeInTheDocument();
    expect(screen.queryByText(/Loading rows/)).not.toBeInTheDocument();
  });

  it("virtualizes large sheets to the visible viewport and updates rows on scroll", () => {
    const bigSheet = {
      name: "Ledger",
      rows: Array.from({ length: 1_000 }, (_, i) => [`Row ${i + 1}`, String(i + 1)]),
      truncated: false,
    };

    render(<SheetGrid sheets={[bigSheet]} />);

    const table = screen.getByRole("table", { name: "Ledger" });
    const initialRows = table.querySelectorAll("tbody tr[data-row]");
    expect(initialRows.length).toBeGreaterThan(0);
    expect(initialRows.length).toBeLessThan(VIRTUALIZE_SHEET_ROWS);
    expect(table.querySelector('td[data-row="0"][data-col="0"]')).toHaveTextContent("Row 1");
    expect(table.querySelector('td[data-row="500"][data-col="0"]')).toBeNull();
    expect(screen.queryByText(/Loading rows/)).not.toBeInTheDocument();

    const grid = must(table.parentElement, "grid container");
    Object.defineProperty(grid, "clientHeight", { configurable: true, value: 560 });
    Object.defineProperty(grid, "scrollTop", {
      configurable: true,
      value: 500 * 28,
      writable: true,
    });
    fireEvent.scroll(grid);

    const scrolledRows = table.querySelectorAll("tbody tr[data-row]");
    expect(scrolledRows.length).toBeLessThan(VIRTUALIZE_SHEET_ROWS);
    expect(table.querySelector('td[data-row="500"][data-col="0"]')).toHaveTextContent("Row 501");
    expect(table.querySelector('td[data-row="0"][data-col="0"]')).toBeNull();
  });

  it("supports click, shift-click, drag selection, keyboard navigation, and TSV copy", async () => {
    const writeText = vi.fn(async () => undefined);
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText },
    });

    render(<SheetGrid sheets={[SAMPLE_SHEET]} />);
    const table = screen.getByRole("table", { name: "Budget" });
    const cellAt = (row: number, col: number) =>
      must(
        table.querySelector<HTMLTableCellElement>(`td[data-row="${row}"][data-col="${col}"]`),
        `cell (${row}, ${col})`,
      );

    fireEvent.mouseDown(cellAt(1, 1), { button: 0 });
    fireEvent.mouseUp(window);

    let bar = screen.getByRole("status", { name: "Selection summary" });
    expect(within(bar).getByText("B2")).toBeInTheDocument();
    expect(within(bar).getByText("1 cell")).toBeInTheDocument();
    expect(within(bar).getByText("Sum 1,200.5")).toBeInTheDocument();

    fireEvent.mouseDown(cellAt(2, 2), { button: 0, shiftKey: true });
    bar = screen.getByRole("status", { name: "Selection summary" });
    expect(within(bar).getByText("B2:C3")).toBeInTheDocument();
    expect(within(bar).getByText("4 cells")).toBeInTheDocument();
    expect(within(bar).getByText("Sum 2,200")).toBeInTheDocument();

    fireEvent.click(within(bar).getByRole("button", { name: "Copy" }));
    await waitFor(() => expect(writeText).toHaveBeenCalledWith("$1,200.50\t800\n250\t-50.5"));
    await waitFor(() =>
      expect(within(bar).getByRole("button", { name: "Copied" })).toBeInTheDocument(),
    );

    fireEvent.mouseDown(cellAt(3, 0), { button: 0 });
    fireEvent.mouseEnter(cellAt(3, 1));
    fireEvent.mouseUp(window);
    fireEvent.mouseEnter(cellAt(0, 0));

    bar = screen.getByRole("status", { name: "Selection summary" });
    expect(within(bar).getByText("A4:B4")).toBeInTheDocument();
    expect(within(bar).queryByText(/^Sum /)).not.toBeInTheDocument();

    const grid = must(table.parentElement, "grid container");
    fireEvent.keyDown(grid, { key: "ArrowUp" });
    expect(within(bar).getByText("B3")).toBeInTheDocument();

    fireEvent.keyDown(grid, { key: "ArrowRight", shiftKey: true });
    expect(within(bar).getByText("B3:C3")).toBeInTheDocument();

    fireEvent.keyDown(grid, { key: "c", ctrlKey: true });
    await waitFor(() => expect(writeText).toHaveBeenLastCalledWith("250\t-50.5"));

    fireEvent.keyDown(grid, { key: "Escape" });
    expect(screen.queryByRole("status", { name: "Selection summary" })).not.toBeInTheDocument();
  });

  it("resets selection when switching sheets", () => {
    const secondSheet = { name: "Summary", rows: [["Total", "42"]], truncated: false };
    render(<SheetGrid sheets={[SAMPLE_SHEET, secondSheet]} />);
    const table = screen.getByRole("table", { name: "Budget" });
    fireEvent.mouseDown(must(table.querySelector('td[data-row="0"][data-col="0"]'), "cell A1"), {
      button: 0,
    });
    fireEvent.mouseUp(window);
    expect(screen.getByRole("status", { name: "Selection summary" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: "Summary" }));
    expect(screen.queryByRole("status", { name: "Selection summary" })).not.toBeInTheDocument();
    expect(screen.getByRole("table", { name: "Summary" })).toBeInTheDocument();
  });

  it("allows up to 10,000 CSV rows in TableView before marking truncated", () => {
    vi.stubGlobal("requestAnimationFrame", () => 1);
    vi.stubGlobal("cancelAnimationFrame", () => undefined);

    const csv2500 = Array.from({ length: 2_500 }, (_, i) => `k${i},${i}`).join("\n");
    const { rerender } = render(<TableView name="medium.csv" text={csv2500} />);
    expect(screen.queryByText(/Download it for the rest/)).not.toBeInTheDocument();

    const csv10050 = Array.from({ length: 10_050 }, (_, i) => `k${i},${i}`).join("\n");
    rerender(<TableView name="large.csv" text={csv10050} />);
    expect(screen.getByText(/Showing the first 10,000 rows/)).toBeInTheDocument();
  });
});
