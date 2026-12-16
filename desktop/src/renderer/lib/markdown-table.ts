// Pure helpers for Markdown table alignment detection, DOM extraction, and Slack/Markdown export.

export type TableAlign = "left" | "right" | "center";

export type TableModel = {
  headers: string[];
  rows: string[][];
  alignments: TableAlign[];
};

const UNSIGNED_NUMBER =
  /^[$€£¥]?(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)(?:%|[kKmMbBtTxX])?$/;
const SIGNED_NUMBER =
  /^(?:[+\-\u2212]?[$€£¥]?|[$€£¥][+\-\u2212])(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)(?:%|[kKmMbBtTxX])?$/;
const PLACEHOLDER_CELL = /^(?:\u2014|\u2013|-|--|n\/a)$/i;
const NUMERIC_COLUMN_THRESHOLD = 0.7;

/** Recognizes numeric, currency, percentage, signed delta, accounting negative, and scale cells. */
export function isNumericCell(value: string): boolean {
  const trimmed = value.trim();
  if (!trimmed) return false;
  if (trimmed.startsWith("(") && trimmed.endsWith(")")) {
    const inner = trimmed.slice(1, -1).trim();
    return inner.length > 0 && UNSIGNED_NUMBER.test(inner);
  }
  return SIGNED_NUMBER.test(trimmed);
}

/** Respects explicit center/right alignment; otherwise right-aligns columns where >=70% of
 * non-placeholder cells are numeric. */
export function detectColumnAlignments(
  rows: readonly (readonly string[])[],
  explicit?: readonly (TableAlign | null | undefined)[],
): TableAlign[] {
  let colCount = explicit?.length ?? 0;
  for (const row of rows) {
    if (row.length > colCount) colCount = row.length;
  }
  const result: TableAlign[] = [];
  for (let col = 0; col < colCount; col++) {
    const given = explicit?.[col];
    if (given === "center" || given === "right") {
      result.push(given);
      continue;
    }
    let nonPlaceholder = 0;
    let numeric = 0;
    for (const row of rows) {
      const value = (row[col] ?? "").trim();
      if (!value || PLACEHOLDER_CELL.test(value)) continue;
      nonPlaceholder++;
      if (isNumericCell(value)) numeric++;
    }
    const isNumericCol =
      numeric >= 1 && nonPlaceholder > 0 && numeric / nonPlaceholder >= NUMERIC_COLUMN_THRESHOLD;
    result.push(isNumericCol ? "right" : "left");
  }
  return result;
}

function normalizeCellText(value: string): string {
  return value.replace(/\s+/g, " ").trim();
}

function padCell(value: string, width: number, align: TableAlign): string {
  const pad = Math.max(0, width - value.length);
  if (align === "right") return " ".repeat(pad) + value;
  if (align === "center") {
    const left = Math.floor(pad / 2);
    return " ".repeat(left) + value + " ".repeat(Math.max(0, pad - left));
  }
  return value + " ".repeat(pad);
}

function columnCountOf(model: TableModel): number {
  let count = Math.max(model.headers.length, model.alignments.length);
  for (const row of model.rows) {
    if (row.length > count) count = row.length;
  }
  return count;
}

/** Formats a table as a fenced monospace code block with aligned columns for pasting into Slack. */
export function formatTableForSlack(model: TableModel): string {
  const colCount = columnCountOf(model);
  if (colCount === 0) return "```\n```";

  const headers = model.headers.map(normalizeCellText);
  const rows = model.rows.map((row) => row.map(normalizeCellText));
  const alignments: TableAlign[] = Array.from(
    { length: colCount },
    (_, i) => model.alignments[i] ?? "left",
  );
  const widths = Array.from({ length: colCount }, (_, col) => {
    let width = Math.max(1, (headers[col] ?? "").length);
    for (const row of rows) {
      const len = (row[col] ?? "").length;
      if (len > width) width = len;
    }
    return width;
  });

  const formatRow = (cells: readonly string[]) =>
    widths
      .map((width, col) => padCell(cells[col] ?? "", width, alignments[col] ?? "left"))
      .join(" | ");

  const lines: string[] = [];
  if (headers.length > 0) {
    lines.push(formatRow(headers));
    const separator =
      colCount === 1
        ? "-".repeat(widths[0] ?? 1)
        : widths
            .map((width, col) => {
              const extra = col === 0 || col === colCount - 1 ? 1 : 2;
              return "-".repeat(width + extra);
            })
            .join("+");
    lines.push(separator);
  }
  for (const row of rows) {
    lines.push(formatRow(row));
  }
  return `\`\`\`\n${lines.join("\n")}\n\`\`\``;
}

function escapeMarkdownCell(value: string): string {
  return normalizeCellText(value).replace(/\\/g, "\\\\").replace(/\|/g, "\\|");
}

function markdownAlignmentMarker(align: TableAlign): string {
  if (align === "right") return "---:";
  if (align === "center") return ":---:";
  return ":---";
}

/** Formats a table as clean GitHub-flavoured Markdown, escaping backslashes and literal pipes. */
export function formatTableAsMarkdown(model: TableModel): string {
  const colCount = columnCountOf(model);
  if (colCount === 0) return "";

  const alignments: TableAlign[] = Array.from(
    { length: colCount },
    (_, i) => model.alignments[i] ?? "left",
  );
  const headerCells = Array.from({ length: colCount }, (_, col) =>
    escapeMarkdownCell(model.headers[col] ?? ""),
  );
  const separatorCells = alignments.map(markdownAlignmentMarker);
  const bodyLines = model.rows.map(
    (row) =>
      `| ${Array.from({ length: colCount }, (_, col) => escapeMarkdownCell(row[col] ?? "")).join(" | ")} |`,
  );

  return [`| ${headerCells.join(" | ")} |`, `| ${separatorCells.join(" | ")} |`, ...bodyLines].join(
    "\n",
  );
}

function parseAlignValue(value: string | null | undefined): TableAlign | null {
  const normalized = value?.trim().toLowerCase();
  if (normalized === "left" || normalized === "right" || normalized === "center") {
    return normalized;
  }
  return null;
}

function cellAlignFromElement(cell: HTMLTableCellElement): TableAlign | null {
  return parseAlignValue(cell.style.textAlign) ?? parseAlignValue(cell.getAttribute("align"));
}

/** Extracts headers, body rows, and resolved column alignments from a rendered DOM table. */
export function extractTableModel(table: HTMLTableElement): TableModel {
  const headRows = table.tHead ? Array.from(table.tHead.rows) : [];
  let headerRow: HTMLTableRowElement | null = headRows.at(-1) ?? null;

  const bodyRows: HTMLTableRowElement[] = [];
  if (table.tBodies.length > 0) {
    for (const tbody of Array.from(table.tBodies)) {
      bodyRows.push(...Array.from(tbody.rows));
    }
  } else if (!table.tHead) {
    bodyRows.push(...Array.from(table.rows));
  }

  if (!headerRow && bodyRows.length > 0) {
    const first = bodyRows[0];
    if (
      first &&
      first.cells.length > 0 &&
      Array.from(first.cells).every((c) => c.tagName === "TH")
    ) {
      headerRow = bodyRows.shift() ?? null;
    }
  }

  const explicit: (TableAlign | null)[] = [];
  const headers: string[] = [];
  if (headerRow) {
    for (const [col, cell] of Array.from(headerRow.cells).entries()) {
      headers.push(normalizeCellText(cell.textContent ?? ""));
      explicit[col] = cellAlignFromElement(cell);
    }
  }

  const rows: string[][] = bodyRows.map((tr) =>
    Array.from(tr.cells).map((cell, col) => {
      if (!explicit[col]) {
        const align = cellAlignFromElement(cell);
        if (align) explicit[col] = align;
      }
      return normalizeCellText(cell.textContent ?? "");
    }),
  );

  const alignments = detectColumnAlignments(rows, explicit);
  return { headers, rows, alignments };
}
