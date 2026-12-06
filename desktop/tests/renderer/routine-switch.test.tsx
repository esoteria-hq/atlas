// A routine that can't run again says Finished or Ended instead of off and offers no Resume; every
// change Atlas refuses says Atlas's own reason, and Run now's every answer is a sentence.
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { RoutineView } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, statuses } from "./open-main-window";

function routine(over: Partial<RoutineView> = {}): RoutineView {
  return {
    id: "pipeline",
    name: "Monday pipeline",
    instruction: "Review my pipeline",
    trigger: { kind: "schedule", cron: "0 9 * * 1", timezone: "UTC" },
    timezone: "UTC",
    enabled: true,
    next_at: 1800000000,
    runs: [],
    skipped: [],
    ...over,
  };
}

const AUTOMATION = {
  subject: "invoice:123",
  reason: "The invoice needs attention",
  goal: "Handle invoice 123",
  explicit_timing: true,
  completion_condition: "Invoice paid",
  unbounded: false,
  origins: [],
};

async function openRoutines(engine: FakeEngine) {
  const opened = await openMainWindow({ engine });
  await railTo(opened.user, "Routines");
  return opened;
}

const said = (words: string) =>
  waitFor(() => expect(statuses().some((status) => status?.includes(words))).toBe(true));

it("a one-off that ran says Finished, offers no Resume, and switching it on says why", async () => {
  const engine = new FakeEngine();
  engine.routines.set(
    "nudge",
    routine({
      id: "nudge",
      name: "Renewal nudge",
      trigger: { kind: "once", at: 1700000000 },
      next_at: null,
      enabled: false,
    }),
  );
  const { user } = await openRoutines(engine);
  // A row: its ended word after when it ran, its line under it and said to a screen reader.
  const name = await screen.findByRole("button", { name: "Renewal nudge" });
  const card = name.closest("li") as HTMLElement;
  expect(card).toHaveTextContent("Once · Finished");
  expect(name).toHaveAccessibleDescription(/Finished: it ran its one time/);
  expect(card).not.toHaveTextContent(/off/);

  await user.click(within(card).getByRole("switch", { name: "Renewal nudge" }));
  await said("Reschedule this completed one-off routine before enabling it.");

  await user.click(within(card).getByRole("button", { name: /^Renewal nudge/ }));
  const sheet = await screen.findByRole("dialog", { name: "Renewal nudge" });
  expect(within(sheet).queryByRole("button", { name: "Resume" })).toBeNull();
});

it("an ended goal says Ended and switching it on says why", async () => {
  const engine = new FakeEngine();
  engine.routines.set(
    "invoice",
    routine({
      id: "invoice",
      name: "Invoice reminder",
      enabled: false,
      next_at: null,
      automation: { ...AUTOMATION, state: "expired" },
    }),
  );
  const { user } = await openRoutines(engine);
  const name = await screen.findByRole("button", { name: "Invoice reminder" });
  const card = name.closest("li") as HTMLElement;
  expect(card).toHaveTextContent(/ · Ended/);
  await user.click(within(card).getByRole("switch", { name: "Invoice reminder" }));
  await said("This routine has ended. Give it a new end date or goal before switching it on.");
});

it("Resume refused by Atlas says Atlas's reason", async () => {
  const engine = new FakeEngine();
  engine.routines.set("pipeline", routine({ enabled: false }));
  engine.handlers["routine.set"] = (_params, { refuse }) =>
    refuse({ code: -32602, message: "Resume the originating goal first." });
  const { user } = await openRoutines(engine);
  await user.click(await screen.findByRole("button", { name: /^Monday pipeline/ }));
  const sheet = await screen.findByRole("dialog", { name: "Monday pipeline" });
  await user.click(within(sheet).getByRole("button", { name: "Resume" }));
  await said("Resume the originating goal first.");
  expect(statuses().some((status) => status?.includes("could not confirm"))).toBe(false);
});

it("Stop that Atlas can't make says so", async () => {
  const engine = new FakeEngine();
  engine.routines.set(
    "invoice",
    routine({
      id: "invoice",
      name: "Invoice reminder",
      automation: { ...AUTOMATION, state: "active" },
    }),
  );
  engine.handlers["routine.stop"] = (_params, { answer }) => answer({ accepted: false });
  const { user } = await openRoutines(engine);
  await user.click(await screen.findByRole("button", { name: /^Invoice reminder/ }));
  const sheet = await screen.findByRole("dialog", { name: "Invoice reminder" });
  await user.click(within(sheet).getByRole("button", { name: "Stop this goal" }));
  await said("That routine was deleted, so there is nothing to stop.");
});

it("Add refused by Atlas says Atlas's reason", async () => {
  const engine = new FakeEngine();
  engine.work.suggestions = [
    {
      id: "deals-gone-cold",
      area: "sales",
      name: "Deals gone cold",
      what: "Every Monday, the deals that went quiet.",
      cadence: "Every Monday at 9 am",
      evidence: "Three deals went quiet last week.",
    },
  ];
  engine.handlers["routine.suggestion_add"] = (_params, { refuse }) =>
    refuse({ code: -32602, message: "You already have a routine like this one." });
  const { user } = await openRoutines(engine);
  const offer = await screen.findByRole("article", { name: "Deals gone cold" });
  await user.click(within(offer).getByRole("button", { name: "Add routine" }));
  await said("You already have a routine like this one.");
});

it.each([
  ["saturated", "Atlas has too much work queued to start Monday pipeline now."],
  ["deduplicated", "Monday pipeline already ran for this, so Atlas didn't run it twice."],
] as const)("Run now answered %s says it in a sentence", async (status, words) => {
  const engine = new FakeEngine();
  engine.routines.set("pipeline", routine());
  engine.work.runStatus = status;
  const { user } = await openRoutines(engine);
  await user.click(await screen.findByRole("button", { name: /^Monday pipeline/ }));
  const sheet = await screen.findByRole("dialog", { name: "Monday pipeline" });
  await user.click(within(sheet).getByRole("button", { name: "Run it now" }));
  await said(words);
});
