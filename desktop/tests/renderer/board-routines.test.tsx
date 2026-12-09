// An area's routines, in the page's right column: a routine is placed only by a record of
// this area's `Add routine` press (by the built-in it turns on, else by name); its row says its
// cadence and its next run in the Routines page's words, from the routine's own fields.
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { Routine } from "../../src/renderer/api/routines";
import type { AtlasSources } from "../../src/renderer/api/sources";
import { boardShelves, BoardView, RoutinesSide } from "../../src/renderer/app/work/board";
import type { AddedHere } from "../../src/renderer/app/work/added-here";
import { routinesOf } from "../../src/renderer/app/work/board/board-data";
import { nextWhen } from "../../src/renderer/app/routines";
import { createNavigator } from "../../src/renderer/store/nav";
import { draw, emptyReads, fakeSources, NOW } from "./board-fixtures";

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

  it("draws nothing with no record and no routine in this area", () => {
    expect(boardShelves(emptyReads("sales", { routines: ROUTINES })).routines).toEqual([]);
  });

  it("places routines the engine files in this area, without duplicates against added-here", () => {
    const engineSales = routine("r-engine-sales", "Weekly sales check", {
      area: "sales",
    });
    const engineMarketing = routine("r-engine-mkt", "Competitor brief", {
      area: "marketing",
    });
    const both = routine("r-both", "Deals gone cold", { area: "sales" });
    const reads = emptyReads("sales", {
      routines: [engineSales, engineMarketing, both],
      added: [added("Deals gone cold")],
    });
    expect(boardShelves(reads).routines.map((r) => r.id)).toEqual(["r-both", "r-engine-sales"]);
    expect(
      boardShelves(
        emptyReads("marketing", { routines: [engineSales, engineMarketing] }),
      ).routines.map((r) => r.id),
    ).toEqual(["r-engine-mkt"]);
  });

  it("says the cadence and the next run in the Routines page's words, and opens it there", async () => {
    const user = userEvent.setup();
    const navigator = createNavigator();
    const reads = emptyReads("sales", {
      routines: ROUTINES,
      added: [added("Deals gone cold")],
    });
    draw(<RoutinesSide routines={boardShelves(reads).routines} now={NOW} />, {
      navigator,
    });
    const row = screen.getByRole("button", { name: "Deals gone cold" });
    const first = must(ROUTINES[0]);
    expect(row).toHaveTextContent(
      `Next ${nextWhen(first.next ?? "", new Date(NOW))} · every weekday at 8 am`,
    );
    expect(row.querySelector('[data-icon="repeat"]')).not.toBeNull();
    await user.click(row);
    expect(navigator.$nav.get()).toMatchObject({
      section: "routines",
      id: "r-cold",
    });
  });

  it("says the next run on the user's own clock, not this computer's", async () => {
    // 3 pm UTC on this computer's clock is 4 am the next day in Auckland; the run, 7 pm UTC, is
    // today 7:00 pm here and today 8:00 am there.
    const upcoming = { timezone: "Pacific/Auckland", days: [] };
    const sources = new Proxy(fakeSources().sources, {
      get: (target, name) =>
        name === "upcomingRuns" ? async () => upcoming : Reflect.get(target, name),
    }) as AtlasSources;
    const next = new Date(NOW + 4 * 3_600_000).toISOString();
    draw(<RoutinesSide routines={[routine("r-cold", "Deals gone cold", { next })]} now={NOW} />, {
      sources,
    });
    const row = screen.getByRole("button", { name: "Deals gone cold" });
    await waitFor(() => expect(row).toHaveTextContent("Next today 8:00 am"));
  });

  it("leads with the next run, then the Routines page's short schedule, so a cut drops the schedule", () => {
    const cold = routine("r-cold", "Deals gone cold", {
      cadence: "Every Monday at 9 am (your time zone, wherever you are)",
      trigger: { kind: "schedule", cron: "0 9 * * 1", timezone: null },
    });
    draw(<RoutinesSide routines={[cold]} now={NOW} />);
    const row = screen.getByRole("button", { name: "Deals gone cold" });
    const next = nextWhen(cold.next ?? "", new Date(NOW));
    expect(row.textContent).toBe(`Deals gone coldNext ${next} · every Monday at 9 am`);
  });

  it("says only the schedule for a routine with no next run", () => {
    draw(
      <RoutinesSide routines={[routine("r-cold", "Deals gone cold", { next: null })]} now={NOW} />,
    );
    const row = screen.getByRole("button", { name: "Deals gone cold" });
    expect(row.textContent).toBe("Deals gone coldEvery weekday at 8 am");
  });

  it("is the page's right column's, never a shelf of the board", () => {
    const reads = emptyReads("sales", {
      routines: ROUTINES,
      added: [added("Deals gone cold")],
    });
    const { container } = draw(
      <BoardView reads={reads} shelves={boardShelves(reads)} offline={false} arrived={new Set()} />,
    );
    expect(container.querySelector("[data-shelf=routines]")).toBeNull();
  });
});

function must<T>(value: T | null | undefined): T {
  if (value === undefined || value === null) throw new Error("expected a value");
  return value;
}
