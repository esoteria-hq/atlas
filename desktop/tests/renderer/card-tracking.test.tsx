// Pause, Stop, Resume and Stop bringing these on an Atlas card (.scratch/proactivity/issues/13): the
// card's keys follow its Open item's tracking as the engine says it (`tracking`): Pause and Stop
// while it is followed, Resume (and Stop while paused) once the user paused or stopped it, none
// once the item closed or with no item; each asks the engine and says what it did, and the card
// stays. Stop bringing these, on Atlas's own work only, keeps a rule.
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { ExecutionCard } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { atlasWork } from "./fake-atlas-work";
import { openMainWindow, shownCard, statuses, actOf } from "./open-main-window";

async function pilotCard(tracking: ExecutionCard["tracking"]) {
  const engine = new FakeEngine();
  atlasWork(engine, "pilot", {
    title: "Pilot proposal",
    communication: "Wingtip might buy.",
    open_item_id: "item-1",
    tracking,
    own_work: true,
  });
  const page = await openMainWindow({ engine });
  return { ...page, engine, card: within(await shownCard("Pilot proposal")) };
}

const keys = (card: ReturnType<typeof within>) =>
  ["Pause", "Resume", "Stop"].filter((name) => card.queryByRole("button", { name }));

it.each([
  ["Pause", "pause_tracking", /^Paused\./],
  ["Stop", "stop_tracking", /^Stopped\./],
  ["Stop bringing these", "stop_bringing", /^Got it\. Atlas won't bring cards like this\./],
])("%s on a card asks the engine and says what it did", async (button, action, said) => {
  const { user, engine, card } = await pilotCard("active");

  if (button === "Stop bringing these") {
    // Behind More (R86): three word keys, then More.
    await user.click(card.getByRole("button", { name: "More" }));
    await user.click(await screen.findByRole("menuitem", { name: button }));
  } else await user.click(card.getByRole("button", { name: button }));

  await waitFor(() => expect(statuses()).toContainEqual(expect.stringMatching(said)));
  expect(
    engine.requests.find((request) => request.method === "execution.attention")?.params,
  ).toEqual({ task_id: "pilot", action });
  // Still there, open under its row on Home.
  expect(screen.getByRole("button", { name: actOf("Pilot proposal") })).toHaveAttribute(
    "aria-expanded",
    "true",
  );
});

it.each([
  ["active", ["Pause", "Stop"]],
  ["paused", ["Resume", "Stop"]],
  ["stopped", ["Resume"]],
  // Live 2026-11-03 Pause and Stop showed on a result whose item had closed, and failed.
  [null, []],
] as const)("an item %s offers %j", async (tracking, offered) => {
  const { card } = await pilotCard(tracking);

  expect(keys(card)).toEqual(offered);
});

it("Pause, then Resume: the card's keys follow, and Resume asks the engine", async () => {
  const { user, engine, card } = await pilotCard("active");

  await user.click(card.getByRole("button", { name: "Pause" }));
  // Live 2026-11-03 the toast promised "until you resume it" with no Resume anywhere.
  await waitFor(() => expect(keys(card)).toEqual(["Resume", "Stop"]));
  await user.click(card.getByRole("button", { name: "Resume" }));

  await waitFor(() => expect(statuses()).toContainEqual(expect.stringMatching(/^Resumed\./)));
  await waitFor(() => expect(keys(card)).toEqual(["Pause", "Stop"]));
  expect(
    engine.requests
      .filter((request) => request.method === "execution.attention")
      .map((request) => request.params),
  ).toEqual([
    { task_id: "pilot", action: "pause_tracking" },
    { task_id: "pilot", action: "resume_tracking" },
  ]);
});

it("a card of Atlas's own work that follows no Open item offers Stop bringing these, not Pause or Stop", async () => {
  const engine = new FakeEngine();
  atlasWork(engine, "found", {
    title: "Globex renewed",
    communication: "Nothing new was asked.",
    own_work: true,
  });
  const { user } = await openMainWindow({ engine });
  const card = within(await shownCard("Globex renewed"));

  expect(keys(card)).toEqual([]);
  await user.click(card.getByRole("button", { name: "More" }));
  expect(await screen.findByRole("menuitem", { name: "Stop bringing these" })).toBeVisible();
});

it("a card of work the user asked for offers no Stop bringing these", async () => {
  const engine = new FakeEngine();
  atlasWork(engine, "brief", { title: "Morning brief", communication: "Three meetings today." });
  await openMainWindow({ engine });
  const card = within(await shownCard("Morning brief"));

  expect(card.queryByRole("button", { name: "More" })).toBeNull();
  expect(keys(card)).toEqual([]);
});
