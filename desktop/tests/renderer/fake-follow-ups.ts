// The follow-up emails a routine drafted, waiting as one card group, and Needs you opened on
// them: shared by the card group tests.
import { screen } from "@testing-library/react";
import type { ApprovalCard } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";

export const NOW = Date.UTC(2026, 10, 9, 15, 0) / 1000;

export const followUp = (id: string, to: string, minutesAgo: number): ApprovalCard => ({
  id,
  session_id: "routine-run-1",
  kind: "email.send",
  account: "rowan@example.com",
  summary: `Email to ${to}: Following up`,
  status: "pending",
  edited: false,
  problem: null,
  link: null,
  email: {
    to: [to],
    cc: [],
    bcc: [],
    subject: "Following up",
    body: "Any thoughts on the proposal?",
    thread_id: null,
  },
  calendar: null,
  request: null,
  slack: null,
  note: null,
  text_message: null,
  crm: null,
  spend: null,
  app_action: null,
  app_launch: null,
  campaign: null,
  browser: null,
  finance: null,
  purchase: null,
  proposed_at: NOW - minutesAgo * 60,
  click_only: false,
  yes_word: "Send",
  group: "routine-run-1|email.send|google-1",
  place: "approvals",
  category: "answer",
});

export const FOLLOW_UPS = [
  followUp("card-priya", "priya@acme.com", 1),
  followUp("card-sam", "sam@globex.com", 2),
  followUp("card-dana", "dana@initech.com", 3),
];
/** One the floor keeps: the engine gives it no group. */
export const TO_MANY: ApprovalCard = {
  ...followUp("card-many", "team@acme.com", 4),
  summary: "Email to 14 people at Acme: Webinar",
  group: null,
};

export async function openNeeds(cards: ApprovalCard[]) {
  const engine = new FakeEngine();
  for (const card of cards) engine.cards.set(card.id, structuredClone(card));
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  await screen.findByRole("heading", { level: 1, name: "Needs you" });
  return { ...page, engine };
}
