// Two paused cards of different kinds open one at a time on Home and on Needs you, each line opening
// its card in place (.scratch/home-today-output/issues/08-two-paused-cards-crash.md: opening the
// second crashed the list with "Maximum update depth exceeded").
import { screen, within } from "@testing-library/react";
import type { UserEvent } from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { lineFor, openMainWindow, railTo, cardOf } from "./open-main-window";

const BASE: ApprovalCard = {
  id: "card-1",
  session_id: "session-1",
  kind: "email.send",
  account: "rowan@example.com",
  summary: "",
  status: "failed",
  stuck: true,
  problem: "It didn't go.",
  edited: false,
  link: null,
  email: null,
  calendar: null,
  request: null,
  slack: null,
  crm: null,
  note: null,
  text_message: null,
  spend: null,
  app_action: null,
  app_launch: null,
  campaign: null,
  browser: null,
  finance: null,
  purchase: null,
  proposed_at: Date.now() / 1000,
  click_only: false,
  yes_word: "Send",
  no_word: "Dismiss",
  place: "approvals",
  category: "answer",
};

const EMAIL: ApprovalCard = {
  ...BASE,
  id: "card-email",
  summary: "Email to dana@acme.com: Following up on the pilot",
  heading: "Following up on the pilot",
  email: {
    to: ["dana@acme.com"],
    cc: [],
    bcc: [],
    subject: "Following up on the pilot",
    body: "Hi Dana, here's the pricing for a 20-seat pilot.",
    thread_id: null,
    attached: [],
    replying_to: null,
  },
};

const SLACK: ApprovalCard = {
  ...BASE,
  id: "card-slack",
  kind: "slack.send",
  summary: "Slack message to #deals in Esoteria",
  heading: "Globex renewal: terms sent to Marcus",
  slack: {
    workspace: "Esoteria",
    workspace_address: "esoteria.slack.com",
    destination: {
      channel_id: "C0DEALS",
      label: "#deals",
      kind: "channel",
      shared: false,
      members: 6,
    },
    thread: null,
    text: "Globex renewal: terms sent to Marcus.",
    markup: "Globex renewal: terms sent to Marcus.",
    warnings: [],
  },
};

function bothPaused() {
  const engine = new FakeEngine();
  for (const card of [EMAIL, SLACK])
    engine.cards.set(card.id, { ...structuredClone(card), place: "approvals" });
  return engine;
}

/** Opens the line of the card not open now, then the first one's again: each opens in its place. */
async function openEachInTurn(user: UserEvent, place: HTMLElement) {
  const scope = () => within(place);
  await scope().findByRole("region", { name: cardOf(EMAIL.summary) });
  await user.click(lineFor(SLACK.summary));
  expect(await scope().findByRole("region", { name: cardOf(SLACK.summary) })).toBeVisible();
  expect(lineFor(EMAIL.summary)).toBeVisible();
  await user.click(lineFor(EMAIL.summary));
  expect(await scope().findByRole("region", { name: cardOf(EMAIL.summary) })).toBeVisible();
  expect(lineFor(SLACK.summary)).toBeVisible();
}

describe("two paused cards of different kinds", () => {
  it("open one at a time on Home", async () => {
    const page = await openMainWindow({ engine: bothPaused() });
    const held = await screen.findByRole("region", { name: cardOf("Stopping Atlas") });
    await openEachInTurn(page.user, held);
  });

  it("open one at a time on Needs you", async () => {
    const page = await openMainWindow({ engine: bothPaused() });
    await railTo(page.user, /^Needs you/);
    await openEachInTurn(page.user, document.body);
  });
});
