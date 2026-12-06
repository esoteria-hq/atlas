// A protected sign-in is a card of its own with its own cloud computer; work goes on only after
// Hand back.
import { within } from "@testing-library/react";
import { expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { reviewingCard } from "./fake-execution-reviews";
import { openCard, openMainWindow, railTo, shownCard } from "./open-main-window";

it("a helper's sign-in on Home: Take over that helper's computer, then Hand back carries it on", async () => {
  const engine = new FakeEngine();
  reviewingCard(engine);
  const owner = engine.executions.get("pricing-review");
  if (!owner) throw new Error("Expected the pricing card");
  owner.reviews = [];
  owner.task.wait_reason = "children";
  const child = {
    ...owner.task,
    id: "pricing-helper",
    session_id: "helper-session",
    parent_id: owner.id,
    wait_reason: "sign-in",
  };
  engine.tasks.set(child.id, child);
  const { user } = await openMainWindow({ engine });
  const card = within(await shownCard("Pricing follow-up"));
  expect(card.getByText("Paused")).toBeVisible();
  // Its top line names where its work came from, not "Sign-in"
  // (docs/adr/2026-11-06-cards-say-each-thing-once.md).
  expect(card.queryByText("Sign-in")).toBeNull();
  expect(engine.screenControl).toEqual([]);
  await user.click(await card.findByRole("button", { name: "Take over" }));
  expect(engine.screenControl).toEqual([{ asked: "take_over", session: "helper-session" }]);
  const computer = within(await card.findByRole("complementary", { name: "Screen" }));
  await user.click(computer.getByRole("button", { name: "Hand back" }));
  expect(engine.screenControl.at(-1)).toEqual({
    asked: "hand_back",
    session: "helper-session",
    continued: true,
  });
});

it("keeps two cards' protected computers and handoffs on their own work", async () => {
  const engine = new FakeEngine();
  reviewingCard(engine);
  const first = engine.executions.get("pricing-review");
  if (!first) throw new Error("Expected the pricing card");
  first.reviews = [];
  first.task.wait_reason = "sign-in";
  const second = {
    ...structuredClone(first),
    id: "other-work",
    title: "Other follow-up",
    task: { ...first.task, id: "other-work", session_id: "other-session" },
  };
  engine.executions.set(second.id, second);
  engine.tasks.set(second.id, second.task);
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const firstCard = within(await openCard(user, /Pricing follow-up/));
  expect(engine.screenControl).toEqual([]);
  await user.click(await firstCard.findByRole("button", { name: "Take over" }));
  expect(await firstCard.findByRole("complementary", { name: "Screen" })).toBeVisible();
  const secondCard = within(await openCard(user, /Other follow-up/));
  expect(secondCard.queryByRole("complementary", { name: "Screen" })).not.toBeInTheDocument();
  await user.click(await secondCard.findByRole("button", { name: "Take over" }));
  expect(await secondCard.findByRole("complementary", { name: "Screen" })).toBeVisible();
  expect(engine.screenControl).toEqual([
    { asked: "take_over", session: "event-pricing" },
    { asked: "take_over", session: "other-session" },
  ]);
  const firstAgain = within(await openCard(user, /Pricing follow-up/));
  await user.click(await firstAgain.findByRole("button", { name: "Hand back" }));
  expect(engine.screenControl.at(-1)).toEqual({
    asked: "hand_back",
    session: "event-pricing",
    continued: true,
  });
  const secondAgain = within(await openCard(user, /Other follow-up/));
  expect(await secondAgain.findByRole("button", { name: "Hand back" })).toBeVisible();
});

it("Take over on the Screen itself carries the task waiting on a sign-in on after Hand back", async () => {
  const engine = new FakeEngine();
  reviewingCard(engine);
  const owner = engine.executions.get("pricing-review");
  if (!owner) throw new Error("Expected the pricing card");
  owner.reviews = [];
  owner.task.wait_reason = "sign-in";
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const card = within(await shownCard("Pricing follow-up"));
  await user.click(await card.findByRole("button", { name: "Take over" }));
  const computer = within(await card.findByRole("complementary", { name: "Screen" }));
  await user.click(computer.getByRole("button", { name: "Hand back" }));

  await user.click(await computer.findByRole("button", { name: "Take over" }));
  await user.click(await computer.findByRole("button", { name: "Hand back" }));

  expect(engine.screenControl.at(-1)).toEqual({
    asked: "hand_back",
    session: "event-pricing",
    continued: true,
  });
});
