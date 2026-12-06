// The cards approvals-page.test.tsx and approvals-groups.test.tsx wait on (an invite, an email,
// a send to a list), and Needs you opened with them.
import { act, screen, within } from "@testing-library/react";
import { hear, type SpokenVerb, UNDO_MS } from "../../src/renderer/store/voice";
import type { ApprovalCard } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";

export const NOW = Date.UTC(2026, 9, 9, 15, 0) / 1000;

export const INVITE: ApprovalCard = {
  id: "card-invite",
  session_id: "compose-1",
  kind: "calendar.change",
  account: "rowan@example.com",
  summary: "Invite priya@acme.com: Intro call",
  status: "pending",
  edited: false,
  problem: null,
  link: null,
  email: null,
  calendar: {
    action: "create",
    title: "Intro call",
    start: "2026-10-15T15:00:00+00:00",
    end: "2026-10-15T15:30:00+00:00",
    attendees: ["priya@acme.com"],
    location: "",
    description: "",
    response: null,
  },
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
  yes_word: "Book",
  place: "approvals",
  category: "answer",
};

export const EMAIL: ApprovalCard = {
  ...INVITE,
  id: "card-email",
  session_id: "session-7",
  kind: "email.send",
  summary: "Email to sam@globex.com: Pricing for Q4",
  yes_word: "Send",
  calendar: null,
  email: {
    to: ["sam@globex.com"],
    cc: [],
    bcc: [],
    subject: "Re: Pricing for Q4",
    body: "Hi Sam,\n\nThursday at 2 works.\n\nRowan",
    thread_id: "t-pricing",
  },
  proposed_at: NOW - 600,
};

/** An email to a whole list: the engine marks it click-only, as it reaches many people. */
export const TO_THE_LIST: ApprovalCard = {
  ...EMAIL,
  id: "card-list",
  summary: "Email to 14 people at Acme: Webinar",
  email: {
    ...(EMAIL.email as NonNullable<ApprovalCard["email"]>),
    to: Array.from({ length: 14 }, (_, n) => `p${n}@acme.com`),
  },
  click_only: true,
  proposed_at: NOW - 1200,
};

/** The user said `verb` over Atlas with card `id` lit, long enough ago that its Undo ran out. */
export const said = (id: string, verb: SpokenVerb, words: string) =>
  act(() => hear({ target: id, verb, words, at: Date.now() - UNDO_MS }));

export async function openApprovals(cards: ApprovalCard[] = [INVITE, EMAIL]) {
  const engine = new FakeEngine();
  for (const card of cards) engine.cards.set(card.id, structuredClone(card));
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  await screen.findByRole("heading", { level: 1, name: "Needs you" });
  return { ...page, engine };
}

/** The cards still waiting, in order, by name: the open one and the lines after it (ESO-101). */
export const waiting = () => {
  const list = screen.getByRole("region", { name: "What needs you" });
  return (
    [
      ...within(list).queryAllByRole("region", { name: /^(Invite|Email)/ }),
      ...within(list).queryAllByRole("button", { name: /^(Invite|Email)/ }),
    ]
      .sort((a, b) => (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1))
      // A row is named by its printed title, then its state (R120): the title is what is compared.
      .map((shown) =>
        shown
          .getAttribute("aria-label")
          ?.replace(/, needs (your yes|your answer|you to unblock)$/, ""),
      )
  );
};
export const card = (name: string) => screen.getByRole("region", { name });
