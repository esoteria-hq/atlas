// The cards and words the window's spoken-yes tests share.
import type { ApprovalCard } from "../../src/contract/generated";
import type { FakeEngine } from "./fake-engine";

export const NOW = Date.UTC(2026, 9, 9, 15, 0) / 1000;
export const NEEDS_A_CLICK = { kind: "refused", notice: "This one needs a click." };
export const QUESTION = "Send it to Sam?";

const EMAIL_DRAFT = {
  to: ["sam@globex.com"],
  cc: [],
  bcc: [],
  subject: "Re: Pricing for Q4",
  body: "Hi Sam,\n\nThursday at 2 works.\n\nRowan",
  thread_id: "t-pricing",
};

export const EMAIL: ApprovalCard = {
  id: "card-email",
  session_id: "session-7",
  kind: "email.send",
  account: "rowan@example.com",
  summary: "Email to sam@globex.com: Pricing for Q4",
  status: "pending",
  lifecycle: { status: "pending" },
  edited: false,
  body: { kind: "email.send", email: EMAIL_DRAFT },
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
  body: { kind: "email.send", email: { ...EMAIL_DRAFT, to: ["ana@initech.com"] } },
  proposed_at: NOW - 600,
};

export const ruled = (card: ApprovalCard, rule: unknown): ApprovalCard =>
  ({ ...card, spoken_confirm: rule }) as ApprovalCard;
export const ASKS = { question: QUESTION, wait_ms: 30_000 };
export const decides = (engine: FakeEngine) =>
  engine.requests.filter((request) => request.method === "approval.decide");
