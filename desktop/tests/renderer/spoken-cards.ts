// The cards and words the window's spoken-yes tests share (V7): an email draft, an older one,
// the card as V7's engine sends it, and the decides the engine was asked for.
import type { ApprovalCard } from "../../src/contract/generated";
import type { FakeEngine } from "./fake-engine";

export const NOW = Date.UTC(2026, 9, 9, 15, 0) / 1000;
export const NEEDS_A_CLICK = { kind: "refused", notice: "This one needs a click." };
export const QUESTION = "Send it to Sam?";

export const EMAIL: ApprovalCard = {
  id: "card-email",
  session_id: "session-7",
  kind: "email.send",
  account: "rowan@example.com",
  summary: "Email to sam@globex.com: Pricing for Q4",
  status: "pending",
  edited: false,
  problem: null,
  link: null,
  email: {
    to: ["sam@globex.com"],
    cc: [],
    bcc: [],
    subject: "Re: Pricing for Q4",
    body: "Hi Sam,\n\nThursday at 2 works.\n\nRowan",
    thread_id: "t-pricing",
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
  proposed_at: NOW,
  click_only: false,
  yes_word: "Send",
  place: "approvals",
  category: "answer",
};
export const OLDER: ApprovalCard = {
  ...EMAIL,
  id: "card-older",
  summary: "Email to ana@initech.com: Renewal",
  email: { ...(EMAIL.email as NonNullable<ApprovalCard["email"]>), to: ["ana@initech.com"] },
  proposed_at: NOW - 600,
};

/** The card as V7's engine sends it. */
export const ruled = (card: ApprovalCard, rule: unknown): ApprovalCard =>
  ({ ...card, spoken_confirm: rule }) as ApprovalCard;
export const ASKS = { question: QUESTION, wait_ms: 30_000 };
export const decides = (engine: FakeEngine) =>
  engine.requests.filter((request) => request.method === "approval.decide");
