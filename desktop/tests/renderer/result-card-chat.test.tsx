// Asking Atlas on a result card opens a normal chat with the card attached like a file.
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, shownCard } from "./open-main-window";
import { routineRun } from "./fake-atlas-work";
import { atMidday } from "./midday";

atMidday();

const region = async (name: string | RegExp) => within(await shownCard(name));

it("Ask Atlas opens a new chat with the card attached, sends it with the prompt, and links Open chat", async () => {
  const engine = new FakeEngine();
  routineRun(
    engine,
    "billing-alert",
    "Billing watch",
    {
      title: "Claude paused paid access after a failed $200 renewal",
      about: {
        routine: null,
        item: {
          app: "Gmail",
          ref: "$200.00 payment to Anthropic, PBC was unsuccessful",
          title: "$200.00 payment to Anthropic, PBC was unsuccessful",
          link: "https://mail.google.com/mail/u/0/#inbox/abc",
          state: null,
          people: [],
        },
      },
      communication: "Anthropic confirmed that your paid Claude features are paused.",
    },
    { result: "Anthropic confirmed that your paid Claude features are paused." },
  );
  const { user } = await openMainWindow({ engine });
  const card = await region("Claude paused paid access after a failed $200 renewal");
  await user.click(card.getByRole("button", { name: "Ask Atlas" }));

  const box = await screen.findByRole("textbox", { name: "Message Atlas" });
  expect(box).toHaveAttribute("placeholder", "Ask Atlas about this…");
  expect(screen.getByText("Claude paused paid access after a failed $200 renewal")).toBeVisible();
  expect(screen.queryByText("What should we work on?")).toBeNull();
  expect(engine.requests.filter((r) => r.method === "execution.ask")).toEqual([]);

  await user.type(box, "Check why the card failed{Enter}");
  const run = await engine.nextRun();
  run.complete("I looked into the failed $200 renewal.");

  const submit = engine.requests.find((r) => r.method === "prompt.submit");
  expect(submit?.params).toMatchObject({
    text: "Check why the card failed",
    execution_id: "billing-alert",
  });

  const log = within(screen.getByRole("log", { name: "Messages" }));
  expect(await log.findByText("I looked into the failed $200 renewal.")).toBeVisible();
  expect(log.getByText("Claude paused paid access after a failed $200 renewal")).toBeVisible();
  expect(log.getByText("Check why the card failed")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Remove attached card" })).toBeNull();

  await railTo(user, "Home");
  const cardAfter = await region("Claude paused paid access after a failed $200 renewal");
  const openChat = await cardAfter.findByRole("button", { name: "Open chat" });
  expect(openChat).toBeVisible();

  await user.click(openChat);
  await waitFor(() =>
    expect(
      within(screen.getByRole("log", { name: "Messages" })).getByText(
        "I looked into the failed $200 renewal.",
      ),
    ).toBeVisible(),
  );
  expect(
    within(screen.getByRole("log", { name: "Messages" })).getByText(
      "Claude paused paid access after a failed $200 renewal",
    ),
  ).toBeVisible();
});

it("removing the attached card returns the composer to a normal blank new chat", async () => {
  const engine = new FakeEngine();
  routineRun(
    engine,
    "monday-run",
    "Monday pipeline",
    { title: "Monday pipeline", communication: "Three quiet deals." },
    { result: "Three quiet deals." },
  );
  const { user } = await openMainWindow({ engine });
  const card = await region("Monday pipeline");
  await user.click(card.getByRole("button", { name: "Ask Atlas" }));

  const remove = await screen.findByRole("button", { name: "Remove attached card" });
  await user.click(remove);

  expect(screen.queryByRole("button", { name: "Remove attached card" })).toBeNull();
  expect(await screen.findByText("What should we work on?")).toBeVisible();
});
