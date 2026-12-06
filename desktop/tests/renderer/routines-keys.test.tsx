// Routines by the keyboard: the arrows walk the main column to its end and then the side column
// (Atlas's own, Coming up), never back and forth between the two as their rows sit side by side;
// and Return on a suggestion opens it as Change it first does.
import { screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { RoutineSuggestion } from "../../src/renderer/api/routines";
import { FakeRoutines } from "./fake-routines";
import { BUILT_INS, MARKET, NOW, PIPELINE, at, openRoutines } from "./routines-world";

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

const QUARTER: RoutineSuggestion = {
  id: "s-quarter",
  area: "sales",
  name: "Quarter-end chase",
  what: "list the deals due to close this quarter",
  cadence: "every Monday at 9 am",
  evidence: "You asked about the quarter's deals four times this month.",
  instruction: "List the deals due to close this quarter.",
  schedule: "0 9 * * 1",
  next: at(12, 9),
};

/** Lays the page's rows out in two columns side by side, as a wide window does: the main
 * column's rows 100 px apart, the side column's between them. */
function sideBySide(): { main: HTMLElement[]; side: HTMLElement[] } {
  const rows = [...document.querySelectorAll<HTMLElement>("[data-roving]")];
  const main = rows.filter((row) => !row.closest("aside"));
  const side = rows.filter((row) => row.closest("aside"));
  const place = (row: HTMLElement, top: number) => {
    row.getBoundingClientRect = () => new DOMRect(0, top, 100, 40);
  };
  main.forEach((row, n) => place(row, 100 + 100 * n));
  side.forEach((row, n) => place(row, 150 + 100 * n));
  return { main, side };
}

it("the arrows walk the main column to its end, then the side column", async () => {
  const routines = new FakeRoutines([MARKET, ...BUILT_INS], [QUARTER, PIPELINE]);
  const { user } = await openRoutines(routines);
  await screen.findByRole("article", { name: "Quarter-end chase" });
  const { main, side } = sideBySide();
  expect(side.length).toBeGreaterThan(0);

  main[0]?.focus();
  for (const row of main.slice(1)) {
    await user.keyboard("{ArrowDown}");
    expect(document.activeElement).toBe(row);
  }
  await user.keyboard("{ArrowDown}");
  expect(document.activeElement).toBe(side[0]);
});

it("Return on a suggestion opens it to change first", async () => {
  const routines = new FakeRoutines([MARKET, ...BUILT_INS], [QUARTER]);
  const { user } = await openRoutines(routines);
  (await screen.findByRole("article", { name: "Quarter-end chase" })).focus();

  await user.keyboard("{Enter}");

  const sheet = await screen.findByRole("dialog", { name: "New routine" });
  expect(
    within(sheet).getByRole("textbox", { name: "What should Atlas do, and when?" }),
  ).toHaveValue("Every Monday at 9 am, list the deals due to close this quarter.");
});

it("Return on a suggestion with no words to change puts the keyboard on Add routine", async () => {
  const routines = new FakeRoutines([MARKET, ...BUILT_INS], [PIPELINE]);
  const { user } = await openRoutines(routines);
  const row = await screen.findByRole("article", { name: "Friday pipeline recap" });
  row.focus();

  await user.keyboard("{Enter}");

  expect(document.activeElement).toBe(within(row).getByRole("button", { name: "Add routine" }));
  expect(screen.queryByRole("dialog")).toBeNull();
});
