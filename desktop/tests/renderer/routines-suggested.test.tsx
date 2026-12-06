// Suggested for you on Routines: each suggestion is a row saying what Atlas found, the people or
// companies its evidence names and its money (as an area page's Atlas noticed tile draws them), its
// area and when it would run, with Add routine, Change it first and Not now in place. No card opens
// and nothing is lit; "Add it" and "Not now" said act on the row the user is in.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { RoutineSuggestion } from "../../src/renderer/api/routines";
import { phrasesSaid } from "../../src/renderer/store/say";
import { FakeRoutines } from "./fake-routines";
import { statuses } from "./open-main-window";
import {
  BUILT_INS,
  MARKET,
  NOW,
  PIPELINE,
  openRoutines,
  rowOf,
  suggestionOf,
} from "./routines-world";

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

const RENEWALS: RoutineSuggestion = {
  id: "renewals-closing-soon",
  name: "Renewals closing soon",
  what: "watches the renewals closing in the next two months",
  cadence: "every Monday at 10 am",
  evidence: "Brightwell renewal closes on 12 December, in 24 days.",
  subjects: [
    { name: "Dana Whitfield", page: "people/dana-whitfield.md" },
    { name: "Omar Reyes", page: "people/omar-reyes.md" },
  ],
  figure: { book: "save", amount_cents: 4_800_000, currency: "USD" },
};

it("says the people its evidence names and what is at stake, and nothing for one with neither", async () => {
  const routines = new FakeRoutines([MARKET, ...BUILT_INS], [PIPELINE, RENEWALS]);
  await openRoutines(routines);
  const row = await screen.findByRole("article", { name: "Renewals closing soon" });
  const stakes = row.querySelector("[data-suggestion-stakes]");
  expect(stakes).toHaveTextContent("Dana Whitfield and Omar Reyes");
  expect(stakes?.querySelector("[data-row-money]")).toHaveTextContent("Save $48,000");
  expect([...(stakes?.querySelectorAll("[data-face]") ?? [])].map((f) => f.textContent)).toEqual([
    "DW",
    "OR",
  ]);

  const plain = screen.getByRole("article", { name: "Friday pipeline recap" });
  expect(plain.querySelector("[data-suggestion-stakes]")).toBeNull();
});

const QUARTER: RoutineSuggestion = {
  id: "s-quarter",
  area: "sales",
  name: "Quarter-end chase",
  what: "list the deals due to close this quarter",
  cadence: "every Monday at 9 am",
  evidence: "You asked about the quarter's deals four times this month.",
  subjects: [{ name: "Dana Whitfield", page: "people/dana-whitfield.md" }],
};

it("Atlas's suggestions are rows saying what it found, who, its area and when it would run", async () => {
  const routines = new FakeRoutines([MARKET, ...BUILT_INS], [PIPELINE, QUARTER]);
  await openRoutines(routines);
  const quarter = await screen.findByRole("article", { name: "Quarter-end chase" });
  expect(
    within(quarter).getByText("You asked about the quarter's deals four times this month."),
  ).toBeVisible();
  expect(within(quarter).getByText("Sales")).toBeVisible();
  expect(within(quarter).getByText("Dana Whitfield")).toBeVisible();
  expect(within(quarter).getByText("Would run every Monday at 9 am")).toBeVisible();
  for (const key of ["Add routine", "Change it first", "Not now"])
    expect(within(quarter).getByRole("button", { name: key })).toBeEnabled();
  // No card opens and nothing on the page wears the light.
  expect(document.querySelectorAll(".dotlight")).toHaveLength(0);
  expect(screen.queryByRole("button", { name: "Close card" })).toBeNull();
});

it("Add routine adds a suggestion at once, and Not now sets one aside with Undo", async () => {
  const routines = new FakeRoutines([MARKET, ...BUILT_INS], [PIPELINE, QUARTER]);
  const { user } = await openRoutines(routines);
  await user.click(
    within(await screen.findByRole("article", { name: "Friday pipeline recap" })).getByRole(
      "button",
      { name: "Add routine" },
    ),
  );
  await waitFor(() => expect(statuses()).toContain("Added Friday pipeline recap.Undo"));
  expect(rowOf("Friday pipeline recap")).toBeInTheDocument();
  expect(screen.queryByRole("article", { name: "Friday pipeline recap" })).toBeNull();

  await user.click(
    within(suggestionOf("Quarter-end chase")).getByRole("button", { name: "Not now" }),
  );
  await waitFor(() =>
    expect(statuses()).toContain(
      "Dismissed Quarter-end chase. Atlas won't suggest it again for 30 days.Undo",
    ),
  );
  await waitFor(() =>
    expect(screen.queryByRole("article", { name: "Quarter-end chase" })).toBeNull(),
  );
  await user.click(
    screen.getByRole("button", {
      name: "Undo: Dismissed Quarter-end chase. Atlas won't suggest it again for 30 days",
    }),
  );
  expect(await screen.findByRole("article", { name: "Quarter-end chase" })).toBeInTheDocument();
  expect(routines.calls).toEqual([
    "add s-pipeline",
    "dismiss s-quarter",
    "restore suggestion s-quarter",
  ]);
});

it("Change it first opens New routine on the suggestion's words, under its name", async () => {
  const routines = new FakeRoutines([MARKET, ...BUILT_INS], [PIPELINE]);
  const { user } = await openRoutines(routines);
  await user.click(
    within(await screen.findByRole("article", { name: "Friday pipeline recap" })).getByRole(
      "button",
      { name: "Change it first" },
    ),
  );
  const sheet = await screen.findByRole("dialog", { name: "New routine" });
  expect(
    within(sheet).getByRole("textbox", { name: "What should Atlas do, and when?" }),
  ).toHaveValue("Every Friday at 5 pm, recap the week's pipeline changes");
  expect(await within(sheet).findByRole("textbox", { name: "Routine name" })).toHaveValue(
    "Friday pipeline recap",
  );
  expect(routines.calls).toEqual([]);
});

it("“Add it” said to the suggestion the user is in adds it after its Undo, in the row", async () => {
  const routines = new FakeRoutines([MARKET, ...BUILT_INS], [PIPELINE, QUARTER]);
  const { user, say } = await openRoutines(routines);
  // Two rows and focus in neither: "it" names nothing.
  await screen.findByRole("article", { name: "Quarter-end chase" });
  expect(phrasesSaid("Add it")).toHaveLength(0);
  await user.click(within(suggestionOf("Quarter-end chase")).getByText(/four times/));
  await user.tab();
  expect(phrasesSaid("Add it")).toHaveLength(1);

  expect(await say("Add it")).toMatchObject({ kind: "acted" });
  const row = suggestionOf("Quarter-end chase");
  expect(within(row).getByText(/Adding the routine/)).toBeVisible();
  expect(within(row).queryByRole("button", { name: "Add routine" })).toBeNull();
  expect(routines.calls).toEqual([]);
  await waitFor(() => expect(routines.calls).toEqual(["add s-quarter"]), { timeout: 8_000 });
}, 15_000);

it("“Not now” said to the one suggestion sets it aside after its Undo", async () => {
  const routines = new FakeRoutines([MARKET, ...BUILT_INS], [QUARTER]);
  const { say } = await openRoutines(routines);
  await screen.findByRole("article", { name: "Quarter-end chase" });
  expect(await say("Not now")).toMatchObject({ kind: "acted" });
  expect(within(suggestionOf("Quarter-end chase")).getByText(/Setting it aside/)).toBeVisible();
  await waitFor(() => expect(routines.calls).toEqual(["dismiss s-quarter"]), {
    timeout: 8_000,
  });
}, 15_000);
