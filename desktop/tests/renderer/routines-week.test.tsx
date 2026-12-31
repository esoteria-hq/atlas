// The week over Routines' cards: every run at its hour, tied to its card, pressed for what it did
// or will do, and moved to another time or day by hand or from its note.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { RoutineToSave } from "../../src/renderer/api/routines";
import {
  clockOf,
  cronAt,
  isMovable,
  pulledClock,
  standsOf,
  strikes,
} from "../../src/renderer/app/routines/runs-ahead";
import { stacked } from "../../src/renderer/app/routines/WeekStrip";
import { FakeRoutines } from "./fake-routines";
import { statuses, reachAtlas } from "./open-main-window";
import {
  BUILT_INS,
  COLD,
  NOW,
  PIPELINE,
  at,
  openRoutines,
  routine,
  sayBox,
} from "./routines-world";

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

// The zone the tests' user keeps, whose clock the strip is on.
const ZONE = "Asia/Kolkata";
const CHECK = routine({
  id: "own-check",
  name: "Pipeline check",
  does: "Checks the pipeline.",
  cadence: "every weekday at 7 am",
  schedule: {
    trigger: { kind: "schedule", cron: "0 7 * * 1-5", timezone: null },
    timezone: ZONE,
    endsAt: null,
  },
  editing: { instruction: "Check the pipeline for deals with no next step.", revision: 3 },
});
const LOOKS = { icon: "trend", light: "pine" } as const;
const noon = new Date("2026-10-09T12:00:00+05:30").getTime();
const said = (clock: ReturnType<typeof pulledClock>) => (clock.kind === "cron" ? clock.cron : "");

describe("a week of runs", () => {
  it("stands each coming run at its hour on its own clock, from now on", () => {
    const clock = { kind: "cron", cron: "0 7 * * 1-5", zone: ZONE } as const;
    expect(strikes(clock, noon).slice(0, 2)).toEqual([
      { at: new Date("2026-10-12T07:00:00+05:30").getTime() },
      { at: new Date("2026-10-13T07:00:00+05:30").getTime() },
    ]);
  });

  it("keeps the hour across a change of the clocks", () => {
    const before = new Date("2026-10-30T12:00:00-04:00").getTime();
    const clock = { kind: "cron", cron: "0 9 * * *", zone: "America/New_York" } as const;
    const hours = strikes(clock, before).map((one) =>
      new Date(one.at).toLocaleTimeString("en-US", { timeZone: clock.zone, hour: "numeric" }),
    );
    expect(new Set(hours)).toEqual(new Set(["9 AM"]));
  });

  it("draws runs too many to tell apart as a stretch of the day", () => {
    const [first] = strikes({ kind: "cron", cron: "*/10 6-21 * * *", zone: ZONE }, noon);
    expect(first).toEqual({
      at: noon + 10 * 60_000,
      to: new Date("2026-10-09T21:50:00+05:30").getTime(),
    });
  });

  it("has no run to come of one that is off or stuck, or past its end", () => {
    const kinds = (over: Partial<typeof CHECK>) =>
      standsOf({ ...CHECK, ...over }, LOOKS, noon, ZONE).filter((one) => one.kind === "ahead");
    expect(kinds({}).length).toBeGreaterThan(4);
    expect(kinds({ on: false })).toEqual([]);
    expect(kinds({ stuck: { reason: "No sign-in.", fix: "try_again" } })).toEqual([]);
    expect(kinds({ schedule: { ...CHECK.schedule, endsAt: noon / 1000 } })).toEqual([]);
  });

  it("moves its time on every day, its day on that day alone, and never onto a day it has", () => {
    const clock = { kind: "cron", cron: "0 7 * * 1-5", zone: ZONE } as const;
    const monday = new Date("2026-10-12T07:00:00+05:30").getTime();
    const to = (when: string) => said(pulledClock(clock, monday, new Date(when).getTime(), noon));
    expect(to("2026-10-12T09:30:00+05:30")).toBe("30 9 * * 1-5");
    expect(to("2026-10-11T07:00:00+05:30")).toBe("0 7 * * 0,2,3,4,5");
    expect(to("2026-10-13T08:00:00+05:30")).toBe("0 8 * * 1-5");
    const dates = { ...clock, cron: "0 9 10 * *" };
    const tenth = new Date("2026-10-10T09:00:00+05:30").getTime();
    const later = new Date("2026-10-12T10:00:00+05:30").getTime();
    expect(said(pulledClock(dates, tenth, later, noon))).toBe("0 10 10 * *");
  });

  it("moves only the user's own that runs once a day and can be saved again unchanged", () => {
    expect(isMovable(CHECK)).toBe(true);
    expect(isMovable({ ...CHECK, builtIn: true })).toBe(false);
    expect(isMovable({ ...CHECK, on: false })).toBe(false);
    expect(isMovable({ ...CHECK, editing: {} })).toBe(false);
    expect(cronAt("0 9,17 * * *", 600)).toBeNull();
    expect(clockOf({ ...COLD, schedule: {} }, ZONE)).toMatchObject({ cron: "0 16 * * 5" });
  });

  it("stands runs an hour or two apart as one, the latest, and a day of them as a stretch", () => {
    const runs = (hours: readonly number[]) =>
      hours.map((hour) => ({
        at: new Date(noon - hour * 3_600_000).toISOString(),
        status: "ran" as const,
        output: { said: `${hour}` },
      }));
    const past = (hours: readonly number[]) =>
      standsOf({ ...CHECK, runs: runs(hours) }, LOOKS, noon, ZONE).filter((r) => r.kind === "ran");
    expect(past([1, 1.5, 2])).toMatchObject([{ count: 3, run: { output: { said: "1" } } }]);
    expect(past([1, 5])).toHaveLength(2);
    expect(past([1, 2, 3, 4, 5, 6])).toMatchObject([{ count: 6, to: noon - 3_600_000 }]);
  });

  it("stands runs of one hour on each other, smaller where the hour is full", () => {
    const [one] = standsOf(CHECK, LOOKS, noon, ZONE);
    if (!one) throw new Error("nothing stands");
    const many = (n: number) => Array.from({ length: n }, (_, i) => ({ ...one, key: `${i}` }));
    const at = (n: number) => stacked(many(n), () => 3.3, 128, 180);
    expect(at(3).placed.map((run) => run.level)).toEqual([0, 1, 2]);
    expect(at(3).size).toBeGreaterThan(at(7).size);
    expect(at(7).size).toBeGreaterThan(at(9).size);
  });

  it("names each routine once, at its first run to come, and keeps marks clear of now", () => {
    const [first] = standsOf(CHECK, LOOKS, noon, ZONE);
    if (!first) throw new Error("nothing stands");
    const runs = [
      { ...first, key: "over", kind: "ran" as const, at: 2.99 },
      { ...first, key: "soon", at: 3.01 },
      { ...first, key: "later", at: 4 },
    ];
    const { size, placed } = stacked(runs, (at) => at, 128, 180, 3);
    expect(placed.filter((run) => run.name).map((run) => run.run.key)).toEqual(["soon"]);
    const edge = size / 2 / 128;
    for (const { run, x } of placed)
      if (run.kind === "ran") expect(x + edge).toBeLessThan(3);
      else expect(x - edge).toBeGreaterThan(3);
  });

  it("knows a run by its day, so one that joins as it is pulled moves none of the others", () => {
    const keys = (cron: string) =>
      standsOf(CHECK, LOOKS, noon, ZONE, { kind: "cron", cron, zone: ZONE }).map((run) => run.key);
    // Noon on a Friday: at 7 am it has gone, at 3 pm it is to come.
    const [today, ...rest] = keys("0 15 * * 1-5");
    expect(rest).toEqual(keys("0 7 * * 1-5"));
    expect(rest).not.toContain(today);
  });
});

const runsOf = (id: string, kind = "ahead") =>
  [...document.querySelectorAll<HTMLElement>("[data-run]")].filter(
    (run) => run.dataset.runOf === id && run.dataset.kind === kind,
  );
const nextOf = (id: string) => {
  const [run] = runsOf(id);
  if (!run) throw new Error(`no run of ${id} to come`);
  return run;
};
const cardOf = (name: string) => {
  const card = screen.getByRole("button", { name }).closest("li")?.firstElementChild;
  if (!card) throw new Error(`no card for ${name}`);
  return card;
};

async function openWeek() {
  const saves: RoutineToSave[] = [];
  const routines = new FakeRoutines([CHECK, COLD, ...BUILT_INS], [PIPELINE]);
  const saveRoutine = async (draft: RoutineToSave) => {
    saves.push(draft);
    routines.routines = routines.routines.map((r) =>
      r.id === draft.editing?.id
        ? {
            ...r,
            schedule: { ...r.schedule, trigger: draft.trigger },
            editing: { ...r.editing, revision: (r.editing?.revision ?? 0) + 1 },
          }
        : r,
    );
    return null;
  };
  const page = await openRoutines(routines, { saveRoutine });
  await screen.findByRole("region", { name: "The week" });
  await screen.findByRole("article", { name: "Friday pipeline recap" });
  return { ...page, saves };
}

describe("the week on Routines", () => {
  it("a run lights its card, and a card its runs", async () => {
    const { user } = await openWeek();
    await user.hover(nextOf("own-check"));
    expect(cardOf("Pipeline check")).toHaveAttribute("data-lit");
    expect(runsOf("own-check").every((run) => run.dataset.lit === "")).toBe(true);
    await user.unhover(nextOf("own-check"));
    expect(cardOf("Pipeline check")).not.toHaveAttribute("data-lit");

    await user.hover(cardOf("Pipeline check"));
    expect(nextOf("own-check")).toHaveAttribute("data-lit");
  });

  it("a suggestion, one that is off and words being typed show where they would run", async () => {
    const { user } = await openWeek();
    await user.hover(screen.getByRole("article", { name: "Friday pipeline recap" }));
    expect(runsOf("s-pipeline", "ghost").length).toBeGreaterThan(0);
    await user.hover(cardOf("Deals gone cold"));
    expect(runsOf("s-pipeline", "ghost")).toEqual([]);
    expect(runsOf("own-cold", "ghost").length).toBeGreaterThan(0);
    await user.click(screen.getByRole("switch", { name: "Deals gone cold" }));
    await waitFor(() => expect(runsOf("own-cold").length).toBeGreaterThan(0));
    expect(runsOf("own-cold", "ghost")).toEqual([]);
    await user.unhover(cardOf("Deals gone cold"));
    expect(runsOf("own-cold", "ghost")).toEqual([]);

    reachAtlas();
    await user.type(sayBox(), "Every Friday at 4, send me the week's pipeline");
    expect(runsOf("saying", "ghost").length).toBeGreaterThan(0);
    await user.clear(sayBox());
    expect(document.querySelector('[data-kind="ghost"]')).toBeNull();
  });

  it("a press on a run sets its time and days in place, saved with Undo", async () => {
    const { user, saves } = await openWeek();
    await user.click(nextOf("own-check"));
    const note = screen.getByRole("dialog", { name: "Pipeline check" });
    expect(within(note).getByText("Checks the pipeline.")).toBeVisible();
    await user.click(within(note).getByRole("button", { name: "Saturday" }));
    expect(cardOf("Pipeline check")).toHaveTextContent(/and Saturday at 7 am/);
    expect(saves).toEqual([]);
    await user.click(within(note).getByRole("button", { name: "Save" }));

    await waitFor(() => expect(saves).toHaveLength(1));
    expect(saves[0]).toMatchObject({
      editing: { id: "own-check", revision: 3, on: true, preserveMemory: true },
      task: CHECK.editing?.instruction,
      trigger: { kind: "schedule", cron: "0 7 * * 1,2,3,4,5,6" },
    });
    const undo = await screen.findByRole("button", { name: /^Undo: Pipeline check now runs/ });
    await user.click(undo);
    await waitFor(() => expect(saves).toHaveLength(2));
    await waitFor(() => expect(document.activeElement).toBe(nextOf("own-check")));
    expect(saves[1]).toMatchObject({
      editing: { revision: 4 },
      trigger: { kind: "schedule", cron: "0 7 * * 1-5" },
    });
  });

  it("closed without Save, a note changes nothing", async () => {
    const { user, saves } = await openWeek();
    await user.click(nextOf("own-check"));
    await user.click(screen.getByRole("button", { name: "Saturday" }));
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(cardOf("Pipeline check")).toHaveTextContent("Every weekday at 7 am");
    expect(saves).toEqual([]);
  });

  it("a run pulled along the strip takes its routine with it, and Escape puts it back", async () => {
    const { saves } = await openWeek();
    const pull = (by: number) => {
      const from = { button: 0, clientX: 600, pointerId: 1 };
      const run = nextOf("own-check");
      // Nothing is laid out here, so the run is told where on the strip it stands.
      const x = Number(/calc\(([\d.]+)/.exec(run.style.left)?.[1]) * 128;
      run.getBoundingClientRect = () => new DOMRect(x - 11, 0, 22, 22);
      fireEvent.pointerDown(run, { ...from, clientX: x });
      fireEvent.pointerMove(window, { ...from, clientX: x + by });
    };
    pull(16);
    expect(cardOf("Pipeline check")).toHaveTextContent("Every weekday at 10 am");
    fireEvent.keyDown(window, { key: "Escape" });
    expect(cardOf("Pipeline check")).toHaveTextContent("Every weekday at 7 am");
    fireEvent.pointerUp(window);
    expect(saves).toEqual([]);

    pull(16);
    fireEvent.pointerUp(window);
    await waitFor(() => expect(saves).toHaveLength(1));
    expect(saves[0]?.trigger).toMatchObject({ cron: "0 10 * * 1-5" });
    await waitFor(() =>
      expect(statuses().join()).toContain("Pipeline check now runs every weekday at 10 am."),
    );
  });

  it("a run that is over says what it did and opens the rest", async () => {
    const market = routine({
      id: "own-market",
      name: "Market read",
      runs: [{ at: at(9, 7), status: "ran", output: { said: "Wrote the market page" } }],
    });
    const { user } = await openRoutines(new FakeRoutines([market, ...BUILT_INS]));
    await screen.findByRole("region", { name: "The week" });
    const [run] = runsOf("own-market", "ran");
    if (!run) throw new Error("the run isn't on the strip");
    await user.click(run);
    const note = screen.getByRole("dialog", { name: "Market read" });
    expect(within(note).getByText("Wrote the market page")).toBeVisible();
    expect(within(note).queryByRole("button", { name: "Saturday" })).toBeNull();
    await user.click(within(note).getByRole("button", { name: "All runs" }));
    const sheet = await screen.findByRole("dialog", { name: "Market read" });
    expect(within(sheet).getByRole("list", { name: "Recent runs" })).toBeInTheDocument();
  });
});
