// A text file's words, laid out for reading in a preview.
import { useEffect, useState } from "react";

import { Markdown } from "../../components/markdown";
import type { Coloured } from "../../lib/code-colours";
import { SheetGrid } from "./SheetGrid";

const MOST_ROWS = 10_000;
const MOST_COLUMNS = 100;
const MOST_LINES = 5000;

export const isTable = (name: string) => /\.(csv|tsv)$/i.test(name);

export const isDeck = (name: string) => /\.(pptx?|odp)$/i.test(name);

/** A deck's words as the engine reads them (`<!-- Slide number: N -->` per slide) as a document. */
export function slideWords(text: string): string {
  return text
    .replace(/^<!-- Slide number: (\d+) -->$/gm, "## Slide $1")
    .replace(/^# /gm, "### ")
    .replace(/^### Notes:$/gm, "#### Speaker notes")
    .replace(/^!\[[^\]]*\]\([^)]*\)$/gm, "");
}

export function FileWordsView({
  name,
  document,
  text,
  truncated,
}: {
  name: string;
  document: boolean;
  text: string;
  truncated: boolean;
}) {
  if (isTable(name)) return <TableView name={name} text={text} truncated={truncated} />;
  return (
    <div className="flex min-w-0 flex-col gap-2">
      {document ? (
        <DocumentPage text={isDeck(name) ? slideWords(text) : text} />
      ) : (
        <CodeView name={name} text={text} />
      )}
      {truncated && (
        <p className="m-0 text-faint text-ink-3">
          Showing the first part of this file. Download it for the rest.
        </p>
      )}
    </div>
  );
}

export function DocumentPage({ text }: { text: string }) {
  return (
    <div className="rounded-paper bg-paper-2 px-7 py-6 shadow-lift">
      <Markdown text={text} variant="document" />
    </div>
  );
}

export function TableView({
  name,
  text,
  truncated = false,
}: {
  name: string;
  text: string;
  truncated?: boolean;
}) {
  const read = parseDelimited(text, /\.tsv$/i.test(name) ? "\t" : ",", MOST_ROWS + 2);
  const rows = truncated && !/[\r\n]$/.test(text) ? read.slice(0, -1) : read;
  const sheet = {
    name,
    rows: rows.slice(0, MOST_ROWS).map((row) => row.slice(0, MOST_COLUMNS)),
    truncated:
      truncated || rows.length > MOST_ROWS || rows.some((row) => row.length > MOST_COLUMNS),
  };
  return <SheetGrid sheets={[sheet]} />;
}

const LANGUAGES: Record<string, string> = {
  py: "python",
  js: "javascript",
  mjs: "javascript",
  cjs: "javascript",
  jsx: "javascript",
  ts: "typescript",
  mts: "typescript",
  cts: "typescript",
  tsx: "tsx",
  json: "json",
  yaml: "yaml",
  yml: "yaml",
  html: "html",
  htm: "html",
  css: "css",
  sql: "sql",
  sh: "shellscript",
  bash: "shellscript",
  zsh: "shellscript",
  md: "markdown",
  markdown: "markdown",
};

const languageOf = (name: string) => LANGUAGES[name.split(".").pop()?.toLowerCase() ?? ""];

export function CodeView({ name, text }: { name: string; text: string }) {
  const lines = text.replace(/\n$/, "").split("\n");
  const shown = lines.slice(0, MOST_LINES);
  const coloured = useColours(languageOf(name), shown.join("\n"));
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <ol
        aria-label={`${name}, line by line`}
        className="code-lines m-0 overflow-auto rounded-paper bg-paper-2 py-3 font-mono text-faint leading-5 shadow-lift"
      >
        {shown.map((line, i) => (
          <li key={i} className="pr-4 whitespace-pre">
            {coloured?.[i] ? <ColouredLine runs={coloured[i]} /> : line}
          </li>
        ))}
      </ol>
      {lines.length > MOST_LINES && (
        <p className="m-0 text-faint text-ink-3">
          Showing the first {MOST_LINES.toLocaleString("en-US")} lines. Download it for the rest.
        </p>
      )}
    </div>
  );
}

function ColouredLine({ runs }: { runs: Coloured[] }) {
  return runs.map((run, i) => (
    <span
      key={i}
      style={{
        color: run.color,
        fontStyle: run.italic ? "italic" : undefined,
        fontWeight: run.bold ? 700 : undefined,
      }}
    >
      {run.text}
    </span>
  ));
}

const loadColours = () => import("../../lib/code-colours");

function useColours(language: string | undefined, text: string): Coloured[][] | null {
  const [coloured, setColoured] = useState<{ text: string; lines: Coloured[][] } | null>(null);
  // eslint-disable-next-line effect-reads/no-restricted-syntax -- colours the text with Shiki, loaded only when a file needs it: work, not a read
  useEffect(() => {
    if (!language) return;
    let current = true;
    loadColours()
      .then(({ colourLines }) => colourLines(text, language))
      .then(
        (lines) => {
          if (current) setColoured({ text, lines });
        },
        () => undefined,
      );
    return () => {
      current = false;
    };
  }, [language, text]);
  return language && coloured?.text === text ? coloured.lines : null;
}

/** Rows of a CSV or TSV: quoted fields may hold the separator, quotes ("") and line breaks. */
export function parseDelimited(text: string, separator: string, maxRows = Infinity): string[][] {
  const rows: string[][] = [];
  let row: string[] = [];
  let field = "";
  let quoted = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) {
      if (c === '"' && text[i + 1] === '"') {
        field += '"';
        i++;
      } else if (c === '"') quoted = false;
      else field += c;
    } else if (c === '"' && field === "") quoted = true;
    else if (c === separator) {
      row.push(field);
      field = "";
    } else if (c === "\n" || c === "\r") {
      if (c === "\r" && text[i + 1] === "\n") i++;
      row.push(field);
      rows.push(row);
      if (rows.length >= maxRows) return rows;
      row = [];
      field = "";
    } else field += c;
  }
  if (field !== "" || row.length > 0) rows.push([...row, field]);
  return rows;
}
