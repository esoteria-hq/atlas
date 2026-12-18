// Supercharged Markdown table: auto-right-aligned numeric columns, Copy for Slack, Copy Markdown,
// and an expanded modal viewer.
import {
  Children,
  Fragment,
  isValidElement,
  type CSSProperties,
  type ReactElement,
  type ReactNode,
  useState,
} from "react";
import {
  detectColumnAlignments,
  formatTableAsMarkdown,
  formatTableForSlack,
  type TableAlign,
  type TableModel,
} from "../lib/markdown-table";
import { useTimer } from "../lib/timers";
import { cn } from "../lib/utils";
import { Button } from "./ui/button";
import { Dialog, DialogContent, DialogTitle } from "./ui/dialog";

type CopiedKind = "slack" | "markdown";

type RawElementProps = {
  children?: ReactNode;
  className?: unknown;
  style?: unknown;
  align?: unknown;
  colSpan?: unknown;
  rowSpan?: unknown;
  scope?: unknown;
};

type TableElement = ReactElement<RawElementProps>;

type CellProps = {
  children: ReactNode;
  className: string | undefined;
  style: CSSProperties | undefined;
  align: string | undefined;
  colSpan: number | undefined;
  rowSpan: number | undefined;
  scope: string | undefined;
};

const COPIED_RESET_MS = 1800;

function isCssProperties(value: unknown): value is CSSProperties {
  return typeof value === "object" && value !== null;
}

function readCellProps(element: TableElement): CellProps {
  const { props } = element;
  return {
    children: props.children ?? null,
    className: typeof props.className === "string" ? props.className : undefined,
    style: isCssProperties(props.style) ? props.style : undefined,
    align: typeof props.align === "string" ? props.align : undefined,
    colSpan: typeof props.colSpan === "number" ? props.colSpan : undefined,
    rowSpan: typeof props.rowSpan === "number" ? props.rowSpan : undefined,
    scope: typeof props.scope === "string" ? props.scope : undefined,
  };
}

function flattenElements(node: ReactNode): TableElement[] {
  const result: TableElement[] = [];
  for (const child of Children.toArray(node)) {
    if (!isValidElement<RawElementProps>(child)) continue;
    if (child.type === Fragment) {
      result.push(...flattenElements(child.props.children));
    } else {
      result.push(child);
    }
  }
  return result;
}

function extractText(node: ReactNode): string {
  if (typeof node === "string") return node;
  if (typeof node === "number") return String(node);
  if (node == null || typeof node === "boolean") return "";
  if (Array.isArray(node)) return node.map(extractText).join("");
  if (isValidElement<RawElementProps>(node)) {
    return extractText(node.props.children);
  }
  return "";
}

function parseAlign(value: unknown): TableAlign | null {
  if (typeof value !== "string") return null;
  const normalized = value.trim().toLowerCase();
  if (normalized === "left" || normalized === "right" || normalized === "center") {
    return normalized;
  }
  return null;
}

function readExplicitAlign(element: TableElement): TableAlign | null {
  const { style, align } = readCellProps(element);
  return parseAlign(style?.textAlign) ?? parseAlign(align);
}

function isCellElement(element: TableElement): boolean {
  return element.type === "th" || element.type === "td";
}

function rowCellsOf(row: TableElement): TableElement[] {
  return flattenElements(row.props.children).filter(isCellElement);
}

function extractTableModelFromReact(children: ReactNode): TableModel {
  const sections = flattenElements(children);
  const headRows: TableElement[] = [];
  const bodyRows: TableElement[] = [];

  for (const section of sections) {
    if (section.type === "thead") {
      headRows.push(...flattenElements(section.props.children).filter((el) => el.type === "tr"));
    } else if (section.type === "tbody") {
      bodyRows.push(...flattenElements(section.props.children).filter((el) => el.type === "tr"));
    } else if (section.type === "tr") {
      bodyRows.push(section);
    }
  }

  let headerRow = headRows.at(-1) ?? null;
  if (!headerRow && bodyRows.length > 0) {
    const first = bodyRows[0];
    const firstCells = first ? rowCellsOf(first) : [];
    if (firstCells.length > 0 && firstCells.every((cell) => cell.type === "th")) {
      headerRow = bodyRows.shift() ?? null;
    }
  }

  const explicit: (TableAlign | null)[] = [];
  const headers: string[] = [];
  if (headerRow) {
    for (const [col, cell] of rowCellsOf(headerRow).entries()) {
      headers.push(extractText(cell.props.children).replace(/\s+/g, " ").trim());
      explicit[col] = readExplicitAlign(cell);
    }
  }

  const rows: string[][] = bodyRows.map((row) =>
    rowCellsOf(row).map((cell, col) => {
      if (!explicit[col]) {
        const align = readExplicitAlign(cell);
        if (align) explicit[col] = align;
      }
      return extractText(cell.props.children).replace(/\s+/g, " ").trim();
    }),
  );

  const alignments = detectColumnAlignments(rows, explicit);
  return { headers, rows, alignments };
}

function renderAnnotatedRow(
  row: TableElement,
  alignments: readonly TableAlign[],
  fallbackKey: string,
): ReactNode {
  const rowClass = typeof row.props.className === "string" ? row.props.className : undefined;
  let colIndex = 0;

  const cells = flattenElements(row.props.children).map((cell, cellIdx) => {
    if (!isCellElement(cell)) return cell;
    const props = readCellProps(cell);
    const span = props.colSpan && props.colSpan > 1 ? props.colSpan : 1;
    const align = alignments[colIndex] ?? "left";
    colIndex += span;

    const key = cell.key ?? `${fallbackKey}-c${cellIdx}`;
    const nextStyle =
      span === 1 && props.style?.textAlign && props.style.textAlign !== align
        ? { ...props.style, textAlign: align }
        : props.style;
    const nextClass =
      span === 1 ? cn(props.className, align === "right" && "markdown-num") : props.className;
    const dataAlign = span === 1 ? align : undefined;

    if (cell.type === "th") {
      return (
        <th
          key={key}
          className={nextClass}
          style={nextStyle}
          colSpan={props.colSpan}
          rowSpan={props.rowSpan}
          scope={props.scope}
          data-align={dataAlign}
        >
          {props.children}
        </th>
      );
    }
    return (
      <td
        key={key}
        className={nextClass}
        style={nextStyle}
        colSpan={props.colSpan}
        rowSpan={props.rowSpan}
        data-align={dataAlign}
      >
        {props.children}
      </td>
    );
  });

  return (
    <tr key={row.key ?? fallbackKey} className={rowClass}>
      {cells}
    </tr>
  );
}

function renderAnnotatedTableChildren(
  children: ReactNode,
  alignments: readonly TableAlign[],
): ReactNode {
  return flattenElements(children).map((section, sectionIdx) => {
    const key = section.key ?? `s${sectionIdx}`;
    const rows = flattenElements(section.props.children).map((row, rowIdx) =>
      row.type === "tr" ? renderAnnotatedRow(row, alignments, `${key}-r${rowIdx}`) : row,
    );
    if (section.type === "thead") return <thead key={key}>{rows}</thead>;
    if (section.type === "tbody") return <tbody key={key}>{rows}</tbody>;
    if (section.type === "tfoot") return <tfoot key={key}>{rows}</tfoot>;
    if (section.type === "tr") return renderAnnotatedRow(section, alignments, key);
    return section;
  });
}

function formatTableMeta(rowCount: number, colCount: number): string | null {
  if (colCount === 0) return null;
  const cols = `${colCount} ${colCount === 1 ? "column" : "columns"}`;
  if (rowCount === 0) return cols;
  const rows = `${rowCount} ${rowCount === 1 ? "row" : "rows"}`;
  return `${rows} · ${cols}`;
}

export function MarkdownTable({ children }: { children?: ReactNode }) {
  const [expanded, setExpanded] = useState(false);
  const [copiedKind, setCopiedKind] = useState<CopiedKind | null>(null);
  const timer = useTimer();

  const model = extractTableModelFromReact(children);
  const annotated = renderAnnotatedTableChildren(children, model.alignments);
  const colCount = Math.max(model.headers.length, model.alignments.length);
  const meta = formatTableMeta(model.rows.length, colCount);

  const copyText = (kind: CopiedKind, text: string) => {
    if (!text || typeof navigator === "undefined" || !navigator.clipboard?.writeText) return;
    void navigator.clipboard.writeText(text).then(
      () => {
        setCopiedKind(kind);
        timer.start(COPIED_RESET_MS, () => setCopiedKind(null));
      },
      () => {},
    );
  };

  const copySlack = () => copyText("slack", formatTableForSlack(model));
  const copyMarkdown = () => copyText("markdown", formatTableAsMarkdown(model));

  return (
    <div className="markdown-table-card">
      <div className="markdown-table-bar" data-copy-ignore="true">
        {meta ? <span className="markdown-table-meta">{meta}</span> : <span />}
        <div className="markdown-table-actions">
          <button
            type="button"
            className="markdown-table-btn"
            data-copied={copiedKind === "slack" ? "true" : undefined}
            aria-label={copiedKind === "slack" ? "Copied table for Slack" : "Copy table for Slack"}
            onClick={copySlack}
          >
            {copiedKind === "slack" ? "Copied" : "Copy for Slack"}
          </button>
          <button
            type="button"
            className="markdown-table-btn"
            data-copied={copiedKind === "markdown" ? "true" : undefined}
            aria-label={
              copiedKind === "markdown" ? "Copied table as Markdown" : "Copy table as Markdown"
            }
            onClick={copyMarkdown}
          >
            {copiedKind === "markdown" ? "Copied" : "Markdown"}
          </button>
          <button
            type="button"
            className="markdown-table-btn"
            aria-label="Expand table"
            onClick={() => setExpanded(true)}
          >
            Expand
          </button>
        </div>
      </div>

      <div className="markdown-table-scroll">
        <table className="markdown-table-el">{annotated}</table>
      </div>

      <Dialog open={expanded} onOpenChange={setExpanded}>
        <DialogContent className="markdown-table-modal inset-x-0 top-[8vh] mx-auto flex max-h-[84vh] w-[min(1100px,calc(100vw-48px))] flex-col overflow-hidden rounded-sheet bg-paper-2 shadow-pop">
          <div className="markdown-table-modal-bar">
            <div className="markdown-table-modal-head">
              <DialogTitle className="markdown-table-modal-title">Table</DialogTitle>
              {meta ? <span className="markdown-table-meta">{meta}</span> : null}
            </div>
            <div className="markdown-table-actions">
              <button
                type="button"
                className="markdown-table-btn"
                data-copied={copiedKind === "slack" ? "true" : undefined}
                aria-label={
                  copiedKind === "slack" ? "Copied table for Slack" : "Copy table for Slack"
                }
                onClick={copySlack}
              >
                {copiedKind === "slack" ? "Copied" : "Copy for Slack"}
              </button>
              <button
                type="button"
                className="markdown-table-btn"
                data-copied={copiedKind === "markdown" ? "true" : undefined}
                aria-label={
                  copiedKind === "markdown" ? "Copied table as Markdown" : "Copy table as Markdown"
                }
                onClick={copyMarkdown}
              >
                {copiedKind === "markdown" ? "Copied" : "Markdown"}
              </button>
              <Button type="button" variant="quiet" size="sm" onClick={() => setExpanded(false)}>
                Close
              </Button>
            </div>
          </div>
          <div className="markdown-table-modal-body">
            <div className="markdown-table-scroll">
              <table className="markdown-table-el">{annotated}</table>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
