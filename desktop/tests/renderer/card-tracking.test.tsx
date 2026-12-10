// Pause, Stop, Resume and Stop bringing these on an Atlas card follow its Open item's tracking.
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { OpenItemTracking } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { atlasWork } from "./fake-atlas-work";
import { openMainWindow, shownCard, statuses, actOf } from "./open-main-window";

async function pilotCard(tracking: OpenItemTracking | null) {
  const engine = new FakeEngine();
  atlasWork(engine, "pilot", {
    title: "Pilot proposal",
    communication: "Wingtip might buy.",
    open_item: { id: "item-1", tracking },
    own_work: true,
  });
  const page = await openMainWindow({ engine });
  return { ...page, engine, card: within(await shownCard("Pilot proposal")) };
}

async function menuKeys(
  user: Awaited<ReturnType<typeof openMainWindow>>["user"],
  card: ReturnType<typeof within>,
) {
  const more = card.queryByRole("button", { name: "More" });
  if (!more) return [];
  await user.click(more);
  const found = ["Pause", "Resume", "Stop"].filter((name) =>
    screen.queryByRole("menuitem", { name }),
  );
  await user.keyboard("{Escape}");
  return found;
}

it.each([
  ["Pause", "pause_tracking", /^Paused\./],
  ["Stop", "stop_tracking", /^Stopped\./],
  ["Stop bringing these", "stop_bringing", /^Got it\. Atlas won't bring cards like this\./],
])("%s on a card asks the engine and says what it did", async (button, action, said) => {
  const { user, engine, card } = await pilotCard("active");

  await user.click(card.getByRole("button", { name: "More" }));
  await user.click(await screen.findByRole("menuitem", { name: button }));

  await waitFor(() => expect(statuses()).toContainEqual(expect.stringMatching(said)));
  expect(
    engine.requests.find((request) => request.method === "execution.attention")?.params,
  ).toEqual({ task_id: "pilot", action });
  expect(screen.getByRole("button", { name: actOf("Pilot proposal") })).toHaveAttribute(
    "aria-expanded",
    "true",
  );
});

it.each([
  ["active", ["Pause", "Stop"]],
  ["paused", ["Resume", "Stop"]],
  ["stopped", ["Resume"]],
  [null, []],
] as const)("an item %s offers %j", async (tracking, offered) => {
  const { user, card } = await pilotCard(tracking);

  expect(await menuKeys(user, card)).toEqual(offered);
});

it("Pause, then Resume: the card's keys follow, and Resume asks the engine", async () => {
  const { user, engine, card } = await pilotCard("active");

  await user.click(card.getByRole("button", { name: "More" }));
  await user.click(await screen.findByRole("menuitem", { name: "Pause" }));
  await waitFor(() => expect(statuses()).toContainEqual(expect.stringMatching(/^Paused\./)));
  expect(await menuKeys(user, card)).toEqual(["Resume", "Stop"]);
  await user.click(card.getByRole("button", { name: "More" }));
  await user.click(await screen.findByRole("menuitem", { name: "Resume" }));

  await waitFor(() => expect(statuses()).toContainEqual(expect.stringMatching(/^Resumed\./)));
  expect(await menuKeys(user, card)).toEqual(["Pause", "Stop"]);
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

  await user.click(card.getByRole("button", { name: "More" }));
  expect(await screen.findByRole("menuitem", { name: "Stop bringing these" })).toBeVisible();
  for (const name of ["Pause", "Resume", "Stop"])
    expect(screen.queryByRole("menuitem", { name })).toBeNull();
});

it("a card of work the user asked for offers no Stop bringing these", async () => {
  const engine = new FakeEngine();
  atlasWork(engine, "brief", { title: "Morning brief", communication: "Three meetings today." });
  const { user } = await openMainWindow({ engine });
  const card = within(await shownCard("Morning brief"));

  await user.click(card.getByRole("button", { name: "More" }));
  expect(screen.queryByRole("menuitem", { name: "Stop bringing these" })).toBeNull();
  for (const name of ["Pause", "Resume", "Stop"])
    expect(screen.queryByRole("menuitem", { name })).toBeNull();
});
