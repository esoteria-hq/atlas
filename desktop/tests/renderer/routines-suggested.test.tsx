// Suggested for you on Routines.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { RoutineSuggestion } from "../../src/renderer/api/routines";
import { phrasesSaid } from "../../src/renderer/store/say";
import { FakeRoutines } from "./fake-routines";
import { statuses, undoRunsOut } from "./open-main-window";
import {
  BUILT_INS,
  MARKET,
  NOW,
  PIPELINE,
  TEMPLATES,
  at,
  openRoutines,
  openNewRoutine,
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
  expect(stakes?.querySelector("[data-row-money]")).toHaveTextContent("$48,000 to save");
  expect([...(stakes?.querySelectorAll("[data-face]") ?? [])].map((f) => f.textContent)).toEqual([
    "DW",
    "OR",
  ]);

  const plain = screen.getByRole("article", { name: "Friday pipeline recap" });
  expect(plain.querySelector("[data-suggestion-stakes]")).toBeNull();
});

it("Not now leaves the keyboard on the suggestion beside it, and Undo on the one brought back", async () => {
  const { user } = await openRoutines(
    new FakeRoutines([MARKET, ...BUILT_INS], [PIPELINE, RENEWALS]),
  );
  const gone = await screen.findByRole("article", { name: "Friday pipeline recap" });
  await user.click(within(gone).getByRole("button", { name: "Not now: Friday pipeline recap" }));
  await waitFor(() => expect(screen.queryByText("Friday pipeline recap")).toBeNull());
  await waitFor(() => expect(document.activeElement).toBe(suggestionOf("Renewals closing soon")));
  await user.click(screen.getByRole("button", { name: /^Undo: Dismissed/ }));
  await waitFor(() => expect(document.activeElement).toBe(suggestionOf("Friday pipeline recap")));
});

const QUARTER: RoutineSuggestion = {
  id: "s-quarter",
  area: "sales",
  name: "Quarter-end chase",
  what: "list the deals due to close this quarter",
  cadence: "every Monday at 9 am",
  evidence: "You asked about the quarter's deals four times this month.",
  subjects: [{ name: "Dana Whitfield", page: "people/dana-whitfield.md" }],
  draft: {
    instruction: "List the deals due to close this quarter.",
    schedule: "0 9 * * 1",
    next: at(12, 9),
  },
};

const WEEK_AHEAD: RoutineSuggestion = {
  id: "week-ahead",
  area: "operations",
  name: "Week ahead",
  what: "lays out your coming week each Sunday",
  cadence: "every Sunday at 6 pm",
  evidence: "You have 6 meetings with people outside your company in the next 7 days.",
  draft: {
    instruction:
      "Lay out my coming week day by day.\nThe plan comes to me as this routine's result.",
    schedule: "0 18 * * 0",
    next: at(11, 18),
  },
};

function controlUndoClock() {
  vi.useRealTimers();
  vi.useFakeTimers({ now: NOW, toFake: ["Date", "setTimeout", "clearTimeout"] });
}

it("Atlas's suggestions are rows saying what it found, who, its area and when it would run", async () => {
  const routines = new FakeRoutines([MARKET, ...BUILT_INS], [PIPELINE, QUARTER]);
  await openRoutines(routines);
  const quarter = await screen.findByRole("article", { name: "Quarter-end chase" });
  expect(
    within(quarter).getByText("You asked about the quarter's deals four times this month."),
  ).toBeVisible();
  expect(within(quarter).getByText("Sales")).toBeVisible();
  expect(within(quarter).getByText("Dana Whitfield")).toBeVisible();
  expect(
    within(quarter).getByText("Would run every Monday at 9 am · first Mon 9 am"),
  ).toBeVisible();
  for (const key of ["Add routine", "Change it first", "Not now"])
    expect(
      within(quarter).getByRole("button", { name: `${key}: Quarter-end chase` }),
    ).toBeEnabled();
  expect(document.querySelectorAll(".dotlight")).toHaveLength(0);
  expect(screen.queryByRole("button", { name: "Close card" })).toBeNull();
});

it("Add routine adds a suggestion at once, and Not now sets one aside with Undo", async () => {
  const routines = new FakeRoutines([MARKET, ...BUILT_INS], [PIPELINE, QUARTER]);
  const { user } = await openRoutines(routines);
  await user.click(
    within(await screen.findByRole("article", { name: "Friday pipeline recap" })).getByRole(
      "button",
      { name: /^Add routine: / },
    ),
  );
  await waitFor(() => expect(statuses()).toContain("Added Friday pipeline recap."));
  expect(screen.queryByRole("button", { name: /^Undo/ })).toBeNull();
  expect(rowOf("Friday pipeline recap")).toBeInTheDocument();
  expect(screen.queryByRole("article", { name: "Friday pipeline recap" })).toBeNull();

  await user.click(
    within(suggestionOf("Quarter-end chase")).getByRole("button", { name: /^Not now: / }),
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

it("a suggestion changed first or a template picked never takes the place of the user's own unfinished routine", async () => {
  const routines = new FakeRoutines([MARKET, ...BUILT_INS], [QUARTER], TEMPLATES);
  const { user } = await openRoutines(routines);
  const sentence = () =>
    within(screen.getByRole("dialog")).getByRole("textbox", {
      name: "What should Atlas do, and when?",
    });
  const cancel = () =>
    user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel" }));
  await openNewRoutine(user);
  await screen.findByRole("dialog", { name: "New routine" });
  await user.type(sentence(), "Every Friday at 5, recap my pipeline");
  await cancel();

  await user.click(
    within(await screen.findByRole("article", { name: "Quarter-end chase" })).getByRole("button", {
      name: /^Change it first: /,
    }),
  );
  await screen.findByRole("dialog", { name: "New routine" });
  await cancel();
  const ideas = await screen.findByRole("region", { name: "Ideas" });
  await user.click(within(ideas).getByRole("button", { name: /^Week ahead/ }));
  await screen.findByRole("dialog", { name: "New routine" });
  await cancel();
  await openNewRoutine(user);
  await screen.findByRole("dialog", { name: "New routine" });

  expect(sentence()).toHaveValue("Every Friday at 5, recap my pipeline");
});

it("Change it first opens New routine on the suggestion's instruction, when it runs and its name, read as Atlas suggested it", async () => {
  const routines = new FakeRoutines([MARKET, ...BUILT_INS], [PIPELINE, WEEK_AHEAD]);
  const { user } = await openRoutines(routines);
  await user.click(
    within(await screen.findByRole("article", { name: "Week ahead" })).getByRole("button", {
      name: /^Change it first: /,
    }),
  );
  const sheet = await screen.findByRole("dialog", { name: "New routine" });
  expect(
    within(sheet).getByRole("textbox", { name: "What should Atlas do, and when?" }),
  ).toHaveValue(
    "Every Sunday at 6 pm, lay out my coming week day by day. The plan comes to me as this routine's result.",
  );
  expect(within(sheet).getByRole("textbox", { name: "Routine name" })).toHaveValue("Week ahead");
  expect(within(sheet).getByText("Every Sunday at 6 pm")).toBeVisible();
  expect(within(sheet).getByRole("button", { name: "Create routine" })).toBeEnabled();
  expect(routines.readings).toEqual([]);
  expect(routines.calls).toEqual([]);
});

it("a suggestion changed first is added with the new words and schedule, keeps its area and leaves the list", async () => {
  const routines = new FakeRoutines([MARKET, ...BUILT_INS], [PIPELINE, WEEK_AHEAD]);
  const { user } = await openRoutines(routines);
  await user.click(
    within(await screen.findByRole("article", { name: "Week ahead" })).getByRole("button", {
      name: /^Change it first: /,
    }),
  );
  const sheet = await screen.findByRole("dialog", { name: "New routine" });
  const words = within(sheet).getByRole("textbox", { name: "What should Atlas do, and when?" });
  await user.clear(words);
  await user.type(words, "Every Friday at 4, lay out my coming week");
  await waitFor(() => expect(within(sheet).getByText("Every Friday at 4 pm")).toBeVisible(), {
    timeout: 3_000,
  });
  await user.click(within(sheet).getByRole("button", { name: "Create routine" }));

  await waitFor(() =>
    expect(routines.calls).toEqual([
      "add week-ahead as Week ahead: 0 16 * * 5, lay out my coming week",
    ]),
  );
  expect(screen.queryByRole("dialog", { name: "New routine" })).toBeNull();
  await waitFor(() => expect(within(rowOf("Week ahead")).getByText("Operations")).toBeVisible());
  expect(screen.queryByRole("article", { name: "Week ahead" })).toBeNull();
});

it("one that switches on Atlas's own brief says when from its settings, and has nothing to change first", async () => {
  const brief: RoutineSuggestion = {
    id: "brief-before-meetings",
    name: "Brief before every external meeting",
    what: "turns pre-meeting briefs back on",
    cadence: "15 minutes before meetings with someone outside your company",
    evidence: "Pre-meeting briefs are off.",
    turnsOn: "brief:pre",
  };
  await openRoutines(new FakeRoutines([MARKET, ...BUILT_INS], [brief]));
  const row = await screen.findByRole("article", { name: brief.name });
  expect(
    within(row).getByText("Would run 15 minutes before meetings with someone outside your company"),
  ).toBeVisible();
  expect(within(row).getByRole("button", { name: /^Add routine: / })).toBeEnabled();
  expect(within(row).queryByRole("button", { name: /^Change it first: / })).toBeNull();
});

it("“Add it” said to the suggestion the user is in adds it after its Undo, in the row", async () => {
  const routines = new FakeRoutines([MARKET, ...BUILT_INS], [PIPELINE, QUARTER]);
  const { user, say } = await openRoutines(routines);
  await screen.findByRole("article", { name: "Quarter-end chase" });
  expect(phrasesSaid("Add it")).toHaveLength(0);
  await user.click(within(suggestionOf("Quarter-end chase")).getByText(/four times/));
  await user.tab();
  expect(phrasesSaid("Add it")).toHaveLength(1);

  controlUndoClock();
  expect(await say("Add it")).toMatchObject({ kind: "acted" });
  const row = suggestionOf("Quarter-end chase");
  expect(within(row).getByText(/Adding the routine/)).toBeVisible();
  expect(within(row).queryByRole("button", { name: /^Add routine: / })).toBeNull();
  expect(routines.calls).toEqual([]);
  await undoRunsOut();
  expect(routines.calls).toEqual(["add s-quarter"]);
}, 15_000);

it("“Not now” said to the one suggestion sets it aside after its Undo", async () => {
  const routines = new FakeRoutines([MARKET, ...BUILT_INS], [QUARTER]);
  const { say } = await openRoutines(routines);
  await screen.findByRole("article", { name: "Quarter-end chase" });
  controlUndoClock();
  expect(await say("Not now")).toMatchObject({ kind: "acted" });
  expect(within(suggestionOf("Quarter-end chase")).getByText(/Setting it aside/)).toBeVisible();
  expect(routines.calls).toEqual([]);
  await undoRunsOut();
  expect(routines.calls).toEqual(["dismiss s-quarter"]);
}, 15_000);
