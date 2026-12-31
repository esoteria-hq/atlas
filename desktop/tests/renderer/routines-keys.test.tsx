// Routines by the keyboard: the arrows walk the lane in its order, wherever a card's keys sit, up
// from a card is its next run on the week and down from a run its card, and Return on a suggestion
// opens it as Change it first does.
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
  draft: {
    instruction: "List the deals due to close this quarter.",
    schedule: "0 9 * * 1",
    next: at(12, 9),
  },
};

it("the arrows walk the lane from its suggestions to Atlas's own", async () => {
  const routines = new FakeRoutines([MARKET, ...BUILT_INS], [QUARTER, PIPELINE]);
  const { user } = await openRoutines(routines);
  await screen.findByRole("article", { name: "Quarter-end chase" });
  const rows = [...document.querySelectorAll<HTMLElement>("[data-roving]")];
  // Drawn out of their order, as keys along a card's foot sit below its name.
  rows.forEach((row, n) => {
    row.getBoundingClientRect = () => new DOMRect(0, n % 2 ? 100 : 200, 100, 40);
  });
  const own = screen.getByRole("region", { name: "Atlas's own" });
  expect(rows.some((row) => own.contains(row))).toBe(true);

  rows[0]?.focus();
  for (const row of rows.slice(1)) {
    await user.keyboard("{ArrowRight}");
    expect(document.activeElement).toBe(row);
  }
});

it("up from a card is its next run on the week, the arrows go along the hours, down is the card", async () => {
  const { user } = await openRoutines(new FakeRoutines([MARKET, ...BUILT_INS]));
  const card = await screen.findByRole("button", { name: "Monday market read" });
  card.focus();

  await user.keyboard("{ArrowUp}");
  const next = screen.getByRole("button", { name: "Mon 7 am, Monday market read" });
  expect(document.activeElement).toBe(next);
  expect(card.closest("li")?.firstElementChild).toHaveAttribute("data-lit");

  await user.keyboard("{Home}");
  const last = screen.getByRole("button", {
    name: "Mon 7:02 am, Monday market read: Wrote the market page",
  });
  expect(document.activeElement).toBe(last);

  await user.keyboard("{ArrowDown}");
  expect(document.activeElement).toBe(card);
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

  expect(document.activeElement).toBe(within(row).getByRole("button", { name: /^Add routine: / }));
  expect(screen.queryByRole("dialog")).toBeNull();
});
