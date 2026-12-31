// What ⌘K can find: each row's words, its scope, its group and where it goes.
import type { SnippetPart } from "../../../contract/generated";
import type { IconName } from "../../components/icon";
import type { NavOpts } from "../../lib/nav-stack";
import type { Section } from "./nav";

export type PaletteScope =
  "all" | "needs" | "team" | "code" | "sessions" | "meetings" | "people" | "made" | "routines";

interface PaletteScopeDef {
  id: PaletteScope;
  label: string;
}

export const PALETTE_SCOPES: readonly PaletteScopeDef[] = [
  { id: "all", label: "All" },
  { id: "needs", label: "Needs you" },
  { id: "team", label: "Team" },
  { id: "code", label: "Code" },
  { id: "sessions", label: "Chats" },
  { id: "meetings", label: "Meetings" },
  { id: "people", label: "People" },
  { id: "made", label: "Library" },
  { id: "routines", label: "Routines" },
];

export type PaletteFilter = "today" | "waiting";

export const PALETTE_FILTERS: readonly { id: PaletteFilter; label: string }[] = [
  { id: "today", label: "Today" },
  { id: "waiting", label: "Waiting for you" },
];

export type PaletteGroup =
  | "Needs you"
  | "Team"
  | "Code"
  | "Go to"
  | "Atlas does"
  | "Library"
  | "Sessions"
  | "People"
  | "Deals"
  | "Topics"
  | "Meetings"
  | "Routines"
  | "Memory"
  | "Settings"
  | "Actions";

interface PaletteMeta {
  label: string;
  today?: true;
}

export interface PaletteRow {
  key: string;
  group: PaletteGroup;
  label: string;
  /** Its icon, or the logo of the app it is in, in that icon's ink. */
  icon: IconName | { logo: string; icon: IconName };
  to: { section: Section; opts?: NavOpts };
  sub?: string;
  also?: string;
  meta?: PaletteMeta;
  snippet?: SnippetPart[];
  run?: () => void;
}

export const MOST_STARTERS = 5;

export const MAX_HITS = 10;

export const MAX_SCOPE_HITS = 14;

export function rowMatchesScope(row: PaletteRow, scope: PaletteScope): boolean {
  switch (scope) {
    case "all":
      return true;
    case "needs":
      return row.group === "Needs you";
    case "team":
      return row.group === "Team";
    case "code":
      return row.group === "Code";
    case "sessions":
      return row.group === "Sessions";
    case "meetings":
      return row.group === "Meetings";
    case "people":
      return row.group === "People" || row.group === "Deals" || row.group === "Topics";
    case "made":
      return row.group === "Library";
    case "routines":
      return row.group === "Routines";
  }
}

export function rowMatchesFilter(row: PaletteRow, filter: PaletteFilter | null): boolean {
  if (!filter) return true;
  if (filter === "waiting") return row.group === "Needs you";
  return row.meta?.today === true;
}

/** Each group's rows together, the groups in the order their first rows came: one heading each. */
export function byGroup(rows: readonly PaletteRow[]): PaletteRow[] {
  const groups = new Map<PaletteGroup, PaletteRow[]>();
  for (const row of rows) {
    const together = groups.get(row.group);
    if (together) together.push(row);
    else groups.set(row.group, [row]);
  }
  return [...groups.values()].flat();
}

const escape = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

export function rankRows(
  rows: readonly PaletteRow[],
  typed: string,
  options?: { scope?: PaletteScope; filter?: PaletteFilter | null },
): PaletteRow[] {
  const scope = options?.scope ?? "all";
  const filter = options?.filter ?? null;
  const scoped = rows.filter((row) => rowMatchesScope(row, scope) && rowMatchesFilter(row, filter));
  const query = typed.toLowerCase().trim();
  const limit = scope === "all" ? MAX_HITS : MAX_SCOPE_HITS;

  if (!query) {
    if (scope !== "all" || filter !== null) {
      return scoped.slice(0, limit);
    }
    const actions = scoped.filter((row) => row.group === "Actions").slice(0, 3);
    const curated = [
      ...scoped.filter((row) => row.group === "Needs you").slice(0, 2),
      ...scoped.filter((row) => row.group === "Sessions").slice(0, 3),
      ...scoped.filter((row) => row.group === "Code").slice(0, 2),
      ...scoped.filter((row) => row.group === "Team").slice(0, 2),
      ...scoped.filter((row) => row.group === "Meetings").slice(0, 2),
      ...scoped.filter((row) => row.group === "People").slice(0, 2),
    ];
    const maxMain = Math.max(0, limit - actions.length);
    if (curated.length) {
      const filler =
        curated.length < 5
          ? [
              ...scoped.filter((row) => row.group === "Routines").slice(0, 2),
              ...scoped.filter((row) => row.group === "Go to").slice(0, 4),
            ]
          : [];
      return [...curated, ...filler].slice(0, maxMain).concat(actions);
    }
    const pages = scoped.filter((r) => r.group === "Go to").slice(0, maxMain);
    return [...pages, ...actions];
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
  const ranked = scoped
    .map((row) => [score(row), row] as const)
    .filter((scored): scored is readonly [number, PaletteRow] => scored[0] !== null)
    .sort((a, b) => a[0] - b[0])
    .map(([, row]) => row);
  const starters = ranked.filter((row) => row.group === "Atlas does").slice(0, MOST_STARTERS);
  return ranked
    .filter((row) => row.group !== "Atlas does" || starters.includes(row))
    .slice(0, limit);
}
