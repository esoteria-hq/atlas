// What a piece's leaves say: a document's pages, a deck's slides, a sheet's rows a screen at a
// time, each from the piece's own words, so the shelf and the quick look leaf through the same
// ones.
import { withoutEndDots } from "../../../lib/end-dots";
import { plainText } from "../../../../shared/plain-text";

/** One line of a leaf, by what it is on the page. */
interface Line {
  readonly words: string;
  readonly as: "title" | "head" | "text" | "item" | "code";
}

/** One leaf of a piece. */
export type Leaf =
  | { readonly as: "words"; readonly lines: readonly Line[] }
  | {
      readonly as: "cells";
      readonly head: readonly string[];
      readonly rows: readonly (readonly string[])[];
    };

/** More than this and the hand can't stop on one; the piece itself has the rest. */
const MOST_LEAVES = 24;
/** What a page holds, a line's own height counted as this many letters. */
const PAGE_LETTERS = 1400;
const LINE_LETTERS = 45;
const SLIDE_LINES = 7;
/** A screen of a sheet, under its headings. */
export const ROWS = 11;
const COLUMNS = 6;

const SLIDE = /<!--\s*Slide number:\s*\d+\s*-->/i;
const NOTES = /^#+\s*Notes:?\s*$/im;
const HEAD = /^\s*#{1,6}\s+/;
const ITEM = /^\s*(?:[-*+]|\d{1,3}[.)])\s+/;
const PICTURE = /!\[[^\]]*\]\([^)]*\)/g;
const PAGE = /\.html?$/i;
const TABLE = /\.(csv|tsv)$/i;
const CODE = /\.json$/i;
const CODE_LINES = 26;

/** A web page's words, without its code, its headings and items kept as such. */
const wordsOfPage = (html: string): string =>
  html
    .replace(/<(script|style|head)\b[\s\S]*?<\/\1>/gi, " ")
    .replace(/<h[1-6]\b[^>]*>/gi, "\n# ")
    .replace(/<li\b[^>]*>/gi, "\n- ")
    .replace(/<\/(p|div|h[1-6]|li|tr|section)>/gi, "\n")
    .replace(/<\/t[dh]>/gi, " · ")
    .replace(/<[^>]*>/g, " ")
    .replace(/&nbsp;/g, " ")
    .replace(/&amp;/g, "&");

const tidy = (line: string) =>
  withoutEndDots(
    plainText(line.replace(HEAD, "").replace(ITEM, "").replace(PICTURE, ""))
      .replace(/^\s*[>|]\s*/, "")
      .replace(/\s+/g, " "),
  ).trim();

function linesOf(text: string): Line[] {
  return text.split(/\r?\n/).flatMap((raw) => {
    const words = tidy(raw);
    if (!/[\p{L}\p{N}]/u.test(words)) return [];
    return { words, as: HEAD.test(raw) ? "head" : ITEM.test(raw) ? "item" : "text" };
  });
}

const titled = (lines: readonly Line[]): Line[] =>
  lines.map((line, i) => (i === 0 ? { ...line, as: "title" } : line));

/** A deck's slides, one each even where a slide has no words, so a slide keeps its number. */
function slidesOf(slides: readonly string[]): Leaf[] {
  return slides.slice(0, MOST_LEAVES).map((slide) => ({
    as: "words",
    lines: titled(linesOf(slide.split(NOTES)[0] ?? "").slice(0, SLIDE_LINES)),
  }));
}

/** A document's pages: as many words as a page takes, a heading never left at the foot of one. */
function pagesOf(lines: readonly Line[], opens = true): Leaf[] {
  const pages: Line[][] = [];
  let page: Line[] = [];
  let used = 0;
  for (const line of lines) {
    const takes = Math.max(LINE_LETTERS, line.words.length) + LINE_LETTERS;
    const full = used + takes > PAGE_LETTERS || (line.as === "head" && used > PAGE_LETTERS * 0.6);
    if (full && page.length > 0) {
      pages.push(page);
      page = [];
      used = 0;
    }
    page.push(line);
    used += takes;
  }
  if (page.length > 0) pages.push(page);
  return pages
    .slice(0, MOST_LEAVES)
    .map((one, i) => ({ as: "words", lines: opens && i === 0 ? titled(one) : one }));
}

/** The leaves of a file's own words; none where it has no words to show. */
export function leavesOf(text: string, name: string): Leaf[] {
  if (TABLE.test(name)) return rowLeaves([tableOf(text, name)]);
  if (CODE.test(name)) return codeOf(text);
  const [before = "", ...slides] = text.split(SLIDE);
  const leaves = slides.length > 0 ? slidesOf(slides) : pagesOf(linesOf(plain(before, name)));
  return leaves.some((leaf) => leaf.as === "words" && leaf.lines.length > 0) ? leaves : [];
}

/** Code as it is written, its first screen. */
function codeOf(text: string): Leaf[] {
  const lines = text
    .split(/\r?\n/)
    .slice(0, CODE_LINES)
    .map((words) => ({ words: words.slice(0, 120), as: "code" as const }));
  return lines.some((line) => line.words.trim()) ? [{ as: "words", lines }] : [];
}

const plain = (text: string, name: string) => (PAGE.test(name) ? wordsOfPage(text) : text);

/** A brief's leaves: what it says in one line with its points, then its own sections. */
export function briefLeaves(
  line: string,
  points: readonly string[],
  sections: readonly { label: string; lines?: readonly string[]; md?: string }[] = [],
): Leaf[] {
  const [head, ...rest] = [line, ...points].filter((one) => one.trim());
  const first: Leaf[] = head
    ? [
        {
          as: "words",
          lines: [
            { words: head, as: "title" },
            ...rest.map((words) => ({ words, as: "item" as const })),
          ],
        },
      ]
    : [];
  const said = sections.flatMap((section): Line[] => {
    const lines = [
      ...(section.lines ?? []).map((words) => ({ words, as: "text" as const })),
      ...linesOf(section.md ?? ""),
    ];
    return lines.length > 0 ? [{ words: section.label, as: "head" }, ...lines] : [];
  });
  const more = pagesOf(said, false);
  return [...first, ...more].slice(0, MOST_LEAVES);
}

function tableOf(text: string, name: string): string[][] {
  const by = /\.tsv$/i.test(name) || text.split("\n", 1)[0]?.includes("\t") ? "\t" : ",";
  return text
    .split(/\r?\n/)
    .filter((line) => line.trim())
    .slice(0, ROWS * MOST_LEAVES)
    .map((line) => line.split(by).map((cell) => cell.trim().replace(/^"|"$/g, "")));
}

/** Sheets as leaves: each a screen of rows under the sheet's own headings. */
export function rowLeaves(sheets: readonly (readonly (readonly string[])[])[]): Leaf[] {
  return sheets
    .flatMap((sheet) => {
      const [head, ...rows] = sheet.map((row) => row.slice(0, COLUMNS));
      if (!head) return [];
      const screens = Math.max(1, Math.ceil(rows.length / ROWS));
      return Array.from({ length: screens }, (_, i) => ({
        as: "cells" as const,
        head,
        rows: rows.slice(i * ROWS, (i + 1) * ROWS),
      }));
    })
    .slice(0, MOST_LEAVES);
}

/** The leaf under the hand, by how far across the piece it is, 0 to 1. */
export const leafAt = (across: number, count: number): number =>
  Math.max(0, Math.min(count - 1, Math.floor(across * count)));

/** Things in rows side by side, in order: each next one goes to the row that is shortest so far, so
 * the rows run on together and the newest stand first. `widths` are in the rows' own height. */
export function inRows<T>(items: readonly T[], rows: number, widthOf: (item: T) => number): T[][] {
  const lanes = Array.from({ length: Math.max(1, rows) }, () => ({ items: [] as T[], long: 0 }));
  for (const item of items) {
    const lane = lanes.reduce((best, one) => (one.long < best.long - 0.01 ? one : best));
    lane.items.push(item);
    lane.long += widthOf(item) + 0.1;
  }
  return lanes.map((lane) => lane.items).filter((lane) => lane.length > 0);
}
