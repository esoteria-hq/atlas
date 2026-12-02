// The `Routines` shelf (A-R29): a routine is placed only by a record of this area's `Add routine`
// press (by the built-in it turns on, else by name); its tile says its cadence, its next run in the
// Routines page's words and its runs this week, from the routine's own fields.
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { Routine } from "../../src/renderer/api/routines";
import { boardShelves, BoardView } from "../../src/renderer/app/work/board";
import type { AddedHere } from "../../src/renderer/app/work/added-here";
import { routinesOf } from "../../src/renderer/app/work/board/board-data";
import { nextWhen } from "../../src/renderer/app/routines";
import { createNavigator } from "../../src/renderer/store/nav";
import { draw, emptyReads, NOW } from "./board-fixtures";

const routine = (id: string, name: string, extra: Partial<Routine> = {}): Routine => ({
  id,
  name,
  does: "",
  cadence: "Every weekday at 8 am",
  builtIn: false,
  on: true,
  next: new Date(NOW + 86_400_000).toISOString(),
  running: false,
  hasRuns: true,
  runs: [
    { at: new Date(NOW - 86_400_000).toISOString(), status: "ran" },
    { at: new Date(NOW - 2 * 86_400_000).toISOString(), status: "ran" },
  ] as Routine["runs"],
  ...extra,
});

const added = (name: string, turnsOn: string | null = null): AddedHere => ({
  id: `a-${name}`,
  area: "sales",
  suggestionId: `s-${name}`,
  name,
  turnsOn,
  at: NOW - 60_000,
});

const ROUTINES = [
  routine("r-cold", "Deals gone cold"),
  routine("builtin-pipeline", "Weekly pipeline read", { builtIn: true }),
  routine("r-other", "Made elsewhere"),
];

describe("Routines", () => {
  it("places only routines an added-here record names: by turnsOn, else by name", () => {
    const placed = routinesOf(
      [added("weekly pipeline", "builtin-pipeline"), added("  deals GONE cold "), added("Missing")],
      ROUTINES,
    );
    expect(placed.map((r) => r.id)).toEqual(["builtin-pipeline", "r-cold"]);
  });

  it("draws nothing with no record", () => {
    expect(boardShelves(emptyReads("sales", { routines: ROUTINES })).routines).toEqual([]);
  });

  it("says the cadence, the next run in the Routines page's words and the runs this week", async () => {
    const user = userEvent.setup();
    const navigator = createNavigator();
    const reads = emptyReads("sales", { routines: ROUTINES, added: [added("Deals gone cold")] });
    const { container } = draw(
      <BoardView reads={reads} shelves={boardShelves(reads)} offline={false} arrived={new Set()} />,
      { navigator },
    );
    const tile = screen.getByRole("button", { name: "Deals gone cold" });
    expect(tile).toHaveTextContent("Every weekday at 8 am");
    const first = must(ROUTINES[0]);
    expect(tile).toHaveTextContent(`next ${nextWhen(first.next ?? "", new Date(NOW))}`);
    expect(tile).toHaveTextContent("2 runs this week");
    expect(container.querySelector("[data-shelf=routines] [data-tile-cell]")).toHaveClass("h-32");
    await user.click(tile);
    expect(navigator.$nav.get()).toMatchObject({ section: "routines", id: "r-cold" });
  });
});

describe("the routine tile's mark (2.5)", () => {
  it("draws no 28 px mark: the name, then the 13 px repeat glyph and the cadence, then the foot", () => {
    const reads = emptyReads("sales", { routines: ROUTINES, added: [added("Deals gone cold")] });
    const { container } = draw(
      <BoardView reads={reads} shelves={boardShelves(reads)} offline={false} arrived={new Set()} />,
    );
    const tile = must(container.querySelector<HTMLElement>("[data-shelf=routines] li"));
    // C5, restated: was the repeat glyph at 28 px before the name; now 13 px in its line.
    expect(tile.querySelector('svg[width="28"]')).toBeNull();
    const glyphs = tile.querySelectorAll('svg[data-icon="repeat"]');
    expect(glyphs).toHaveLength(1);
    const glyph = must(glyphs[0]);
    expect(glyph).toHaveAttribute("width", "13");
    const line = must(tile.querySelector("[data-face-line]"));
    expect(line.contains(glyph)).toBe(true);
    expect(line).toHaveTextContent("Every weekday at 8 am");
    expect(line).toHaveClass("text-ink-3");
    const name = must(tile.querySelector("[data-face-name]"));
    expect(name.compareDocumentPosition(line) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});

function must<T>(value: T | null | undefined): T {
  if (value === undefined || value === null) throw new Error("expected a value");
  return value;
}
