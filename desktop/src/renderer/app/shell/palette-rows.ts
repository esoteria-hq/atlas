// What ⌘K can find: each row's words, its group and where it goes.
// Ported from old Atlas apps/desktop/src/renderer/paper/shell/Palette.tsx.
import type { SnippetPart } from "../../../contract/generated";
import type { IconName } from "../../components/icon";
import type { Section } from "./nav";
import type { NavOpts } from "../../lib/nav-stack";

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
  key: string;
  group: PaletteGroup;
  label: string;
  icon: IconName;
  to: { section: Section; opts?: NavOpts };
  sub?: string;
  also?: string;
  snippet?: SnippetPart[];
  run?: () => void;
}

export const MOST_STARTERS = 5;

export const MAX_HITS = 9;

const escape = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

export function rankRows(rows: readonly PaletteRow[], typed: string): PaletteRow[] {
  const query = typed.toLowerCase().trim();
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
