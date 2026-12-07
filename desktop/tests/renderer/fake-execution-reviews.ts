// Reusable owned-review fixtures for full-window execution-card tests.
import type { ApprovalCard } from "../../src/contract/generated";
import { atlasWork } from "./fake-atlas-work";
import type { FakeEngine } from "./fake-engine";

export const PRICING_DRAFT: ApprovalCard = {
  id: "draft-1",
  session_id: "event-pricing",
  kind: "email.send",
  account: "rep@acme.com",
  summary: "Email to priya@acme.com: Pricing",
  status: "pending",
  edited: false,
  problem: null,
  link: null,
  email: {
    to: ["priya@acme.com"],
    cc: [],
    bcc: [],
    subject: "Pricing",
    body: "Hi Priya,\n\nHere is the pricing we discussed.",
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
  proposed_at: 1800000005,
  click_only: false,
  yes_word: "Send",
  place: "approvals",
  category: "answer",
};

/** An event card whose work waits on the pricing email it prepared, as the engine lists it. */
export function reviewingCard(engine: FakeEngine) {
  const draft = { ...structuredClone(PRICING_DRAFT), execution_id: "pricing-review" };
  engine.waiting(draft);
  atlasWork(
    engine,
    "pricing-review",
    {
      origin: { kind: "event", id: "pricing-change" },
      category: "grow",
      communication: "The pricing follow-up waits for your review.",
      needs_you: true,
      reviews: [draft],
      title: "Pricing follow-up",
    },
    {
      session_id: "event-pricing",
      instruction: "Review pricing",
      status: "waiting",
      wait_reason: "approval",
      result: "PRIVATE",
    },
  );
}
