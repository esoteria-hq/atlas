// What ⌘K can find (old Atlas apps/desktop/src/renderer/paper/shell/Palette.tsx): each row's words,
// its group and where it goes, ranked against what the rep typed.
import type { SnippetPart } from "../../../contract/generated";
import type { IconName } from "../../components/icon";
import type { Section } from "./nav";
import type { NavOpts } from "./nav-stack";

/** The groups ⌘K shows rows under; each page that joins ⌘K adds its own. */
export type PaletteGroup =
  | "Go to"
  | "Atlas does"
  | "Made"
  | "Sessions"
  | "People"
  | "Deals"
  | "Topics"
  | "Meetings"
  | "Memory"
  | "Settings";

export interface PaletteRow {
  /** Unique among the rows, so the highlight follows a row, not its place. */
  key: string;
  group: PaletteGroup;
  label: string;
  icon: IconName;
  to: { section: Section; opts?: NavOpts };
  /** Said beside the label, and found by its words: a person's company. */
  sub?: string;
  /** Found by its words, never shown: a person's address. */
  also?: string;
  /** For a session found by words said in it: where they were said, the matched words marked. */
  snippet?: SnippetPart[];
  /** What choosing it does in place of going to `to` (a starter starts its chat, FIX-SPEC-R6 S18). */
  run?: () => void;
}

/** At most this many starters under "Atlas does" (S18). */
export const MOST_STARTERS = 5;

/** At most this many results above "Ask Atlas". */
export const MAX_HITS = 9;

const escape = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** The rows for what was typed, best first: a label that starts with it, then a word in the label
 * that starts with it, then a whole word of what is beside it or its group. Nothing typed: the
 * pages to go to. */
export function rankRows(rows: readonly PaletteRow[], typed: string): PaletteRow[] {
  const query = typed.toLowerCase().trim();
  // Nothing typed (brand v5): your latest chats, people and meetings, what you would open next;
  // pages come once you type (they are already in the rail).
  if (!query) {
    const next = [
      ...rows.filter((row) => row.group === "Sessions").slice(0, 3),
      ...rows.filter((row) => row.group === "People").slice(0, 3),
      ...rows.filter((row) => row.group === "Meetings").slice(0, 2),
    ];
    return next.length
      ? next.slice(0, MAX_HITS)
      : rows.filter((r) => r.group === "Go to").slice(0, 8);
  }
  const wordStart = new RegExp(`(^|[^\\p{L}\\p{N}])${escape(query)}`, "u");
  const wholeWord = new RegExp(`(^|[^\\p{L}\\p{N}])${escape(query)}($|[^\\p{L}\\p{N}])`, "u");
  const score = (row: PaletteRow): number | null => {
    const label = row.label.toLowerCase();
    if (label.startsWith(query)) return 0;
    if (wordStart.test(label)) return 1;
    const beside = `${row.sub ?? ""} ${row.also ?? ""} ${row.group}`.toLowerCase();
    return wholeWord.test(beside) ? 2 : null;
  };
  const ranked = rows
    .map((row) => [score(row), row] as const)
    .filter((scored): scored is readonly [number, PaletteRow] => scored[0] !== null)
    .sort((a, b) => a[0] - b[0])
    .map(([, row]) => row);
  const starters = ranked.filter((row) => row.group === "Atlas does").slice(0, MOST_STARTERS);
  return ranked
    .filter((row) => row.group !== "Atlas does" || starters.includes(row))
    .slice(0, MAX_HITS);
}
