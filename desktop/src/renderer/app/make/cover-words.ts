// What a cover shows of the thing itself, from its own words (`artifact.text`): a page's first
// lines, a deck's first slide, a table's first cells.
import { withoutEndDots } from "../../lib/end-dots";
import { plainText } from "../../../shared/plain-text";

/** A page's or a slide's opening: its first line, and what follows it. */
export interface Opening {
  readonly head: string;
  readonly lines: readonly string[];
}

const MOST_LINES = 6;
const MOST_ROWS = 7;
const MOST_COLUMNS = 4;
const TABLE = /\.(csv|tsv)$/i;
const PAGE = /\.html?$/i;

const tidy = (line: string) =>
  withoutEndDots(
    plainText(line)
      .replace(/^\s*(?:#+|[-*+>]|\|)\s*/, "")
      .replace(/\s+/g, " "),
  ).trim();

const linesOf = (text: string): string[] =>
  text
    .split(/\r?\n/)
    .map(tidy)
    .filter((line) => /[\p{L}\p{N}]/u.test(line));

/** A web page's words, without its code. */
const pageWords = (html: string): string =>
  html
    .replace(/<(script|style|head)\b[\s\S]*?<\/\1>/gi, " ")
    .replace(/<\/(p|div|h[1-6]|li|tr|section)>/gi, "\n")
    .replace(/<\/t[dh]>/gi, " · ")
    .replace(/<[^>]*>/g, " ")
    .replace(/&nbsp;/g, " ")
    .replace(/&amp;/g, "&");

const same = (a: string, b: string) => {
  const key = (words: string) => words.toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
  return key(a) === key(b);
};

/** The first of `text` as a cover sets it, a first line that only repeats `title` left out, since
 * that stands under it; null when there are no other words. A deck's is its first slide alone. */
export function openingOf(text: string, name: string, title: string): Opening | null {
  const slides = text.split(/<!--\s*Slide number:\s*\d+\s*-->/i);
  if (slides.length > 1) {
    const [head, ...lines] = linesOf(slides.find((slide) => slide.trim()) ?? "");
    const [first, ...rest] = head && !same(head, title) ? [head, ...lines] : lines;
    return first ? { head: first, lines: rest.slice(0, 2) } : null;
  }
  const all = linesOf(PAGE.test(name) ? pageWords(text) : text);
  const [head, ...lines] = all[0] && same(all[0], title) ? all.slice(1) : all;
  return head ? { head, lines: lines.slice(0, MOST_LINES) } : null;
}

/** A plain table's first cells, for a file kept as text; null for any other. */
export function cellsOf(text: string, name: string): string[][] | null {
  if (!TABLE.test(name)) return null;
  const by = /\.tsv$/i.test(name) || text.split("\n", 1)[0]?.includes("\t") ? "\t" : ",";
  const rows = text
    .split(/\r?\n/)
    .filter((line) => line.trim())
    .slice(0, MOST_ROWS)
    .map((line) =>
      line
        .split(by)
        .slice(0, MOST_COLUMNS)
        .map((cell) => cell.trim().replace(/^"|"$/g, "")),
    );
  return rows.length > 0 ? rows : null;
}
