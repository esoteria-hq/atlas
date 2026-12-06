// Each start's own glyph (DESIGN-ROUND-START-TILES 2.2, 2.6, 7.3): every one of the 50 rows has a
// mark from the app's icon set; no area wears one glyph more than twice; no start's mark and no
// kind's fallback mark is a glyph the app already uses to say a state, to ask or warn, or to name an
// action, or one of the nine rail glyphs whose meaning a start must not borrow. The held list is not
// typed alone: the states are read from card-state.tsx's own table, the rail's from nav.ts, and
// every other held glyph is written with a file that draws it, which must still draw it.
import { globSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { PAGES, ACCOUNT_MENU } from "../../src/renderer/app/shell/nav";
import { AREAS, type Area } from "../../src/renderer/app/work/areas";
import { STATE_LOOK } from "../../src/renderer/components/card-state";

const RENDERER = join(__dirname, "..", "..", "src", "renderer");
const read = (file: string) => readFileSync(join(RENDERER, file), "utf8");

/** The icon set's names, from its own table. */
const SET = (() => {
  const source = read("components/icon.tsx");
  const table = source.slice(source.indexOf("const PATHS = {"), source.indexOf("\n};"));
  return new Set([...table.matchAll(/^ {2}(\w+):/gm)].map((match) => match[1]));
})();

/** Rail glyphs a start may wear, because it means the same thing there (2.2). */
const RAIL_KEPT = new Set(["cal", "people", "repeat", "sales"]);
/** The rail's glyphs a start must not borrow: the nine of 2.2 and the Work row's, read from the
 * rail. */
const RAIL_HELD = [...PAGES, ...ACCOUNT_MENU]
  .map((page) => page.icon)
  .filter((g) => !RAIL_KEPT.has(g));

/** Glyphs that say a state: card-state.tsx's table. */
const STATES = Object.values(STATE_LOOK).map((look) => look.icon);

/** Glyphs that ask, warn or name an action, each with a file that draws it (7.3). */
const DRAWN_BY: Record<string, string> = {
  help: "app/cards/DidItGoThrough.tsx",
  info: "app/approvals/card-parts.tsx",
  shield: "app/cards/ConnectCard.tsx",
  lock: "app/access/PlanScreen.tsx",
  key: "app/cards/ConnectCard.tsx",
  play: "app/cards/CodingJobCard.tsx",
  search: "app/memory/memory-parts.tsx",
  up: "app/meeting/WriteUpTab.tsx",
  right: "app/calendar/CalendarPage.tsx",
  out: "app/cards/CodingJobCard.tsx",
  download: "app/files/FileKeys.tsx",
  upload: "app/files/FileKeys.tsx",
  copy: "app/connectors/ConsentSheet.tsx",
  undo: "app/connectors/ConnectedList.tsx",
  expand: "app/files/PdfPages.tsx",
  thup: "app/session/AnswerKeys.tsx",
  thdn: "app/session/AnswerKeys.tsx",
  pin: "app/work/StarterTile.tsx",
  more: "app/make/PieceView.tsx",
  plus: "app/calendar/GuestsField.tsx",
  trash: "app/routines/RoutineRows.tsx",
  stop: "app/cards/CodingJobCard.tsx",
  mic: "app/calendar/DayRail.tsx",
  headset: "app/calendar/DayRail.tsx",
  sun: "app/documents/documents-words.ts",
  // One stroke from `search`: the same glass with a cross in it.
  research: "api/engine-connectors.ts",
};

const HELD = new Set([...STATES, ...RAIL_HELD, ...Object.keys(DRAWN_BY)]);

/** Every fault of `areas`' marks against the rules above. */
function faultsOf(areas: readonly Pick<Area, "id" | "kinds" | "starters">[]): string[] {
  const faults: string[] = [];
  for (const area of areas) {
    const uses = new Map<string, number>();
    for (const row of area.starters) {
      if (!row.mark) {
        faults.push(`${row.title}: no mark`);
        continue;
      }
      if (!SET.has(row.mark)) faults.push(`${row.title}: ${row.mark} is not in the set`);
      if (HELD.has(row.mark)) faults.push(`${row.title}: ${row.mark} is held`);
      uses.set(row.mark, (uses.get(row.mark) ?? 0) + 1);
    }
    for (const [mark, n] of uses) if (n > 2) faults.push(`${area.id}: ${mark} worn ${n} times`);
    for (const kind of area.kinds)
      if (HELD.has(kind.mark)) faults.push(`${area.id} ${kind.id}: fallback ${kind.mark} is held`);
  }
  return faults;
}

const WORK = AREAS.filter((area) => area.starters.length > 0);

describe("each start's own glyph", () => {
  it("covers all 50 rows, each from the set, none held, none worn more than twice in an area", () => {
    expect(WORK.flatMap((area) => area.starters)).toHaveLength(50);
    expect(faultsOf(WORK)).toEqual([]);
  });

  it("holds the ten rail glyphs a start must not borrow, read from the rail", () => {
    expect([...RAIL_HELD].sort()).toEqual(
      [
        "finance",
        "gear",
        "home",
        "layers",
        "marketing",
        "ops",
        "pen",
        "plug",
        "work",
        "yes",
      ].sort(),
    );
  });

  it("holds the six state glyphs, read from card-state.tsx", () => {
    expect([...STATES].sort()).toEqual(["alert", "check", "clock", "hand", "pause", "x"]);
  });

  it.each(Object.entries(DRAWN_BY))("%s is still drawn by %s, so it stays held", (glyph, file) => {
    expect(read(file)).toMatch(new RegExp(`(name=|icon: |mark: |icon=)"${glyph}"`));
  });

  it("draws no book's icon anywhere: a book is its dot and its word", () => {
    const files = globSync("**/*.{ts,tsx}", { cwd: RENDERER });
    const drawing = files.filter((file) => /BOOK(\[[^\]]+\]|\.(grow|save))\.icon/.test(read(file)));
    expect(drawing).toEqual([]);
    expect(read("components/book-mark.tsx")).not.toMatch(/\.icon\b/);
  });
});

describe("planted, each must fail", () => {
  const planted = (mark: string, kindMark?: string) =>
    faultsOf(
      WORK.map((area, i) =>
        i === 0
          ? {
              ...area,
              kinds: kindMark
                ? area.kinds.map((kind, k) =>
                    k === 0 ? { ...kind, mark: kindMark as never } : kind,
                  )
                : area.kinds,
              starters: area.starters.map((row, r) =>
                r === 0 ? { ...row, mark: mark as never } : row,
              ),
            }
          : area,
      ),
    );

  it.each(["alert", "clock", "research"])("%s on a start", (mark) => {
    expect(planted(mark).length).toBeGreaterThan(0);
  });

  it("pen as a kind's fallback", () => {
    const first = WORK[0]?.starters[0]?.mark ?? "target";
    expect(planted(first, "pen").length).toBeGreaterThan(0);
  });
});
