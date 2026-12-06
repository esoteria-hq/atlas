// N2 (FIX-SPEC-R5 R7): the Answer tag is the open card's alone. A row on Needs you ends in its
// money (Grow or Save beside a figure) or nothing; a row with no figure still says its kind to a
// screen reader.
import { act, screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, rowOf } from "./open-main-window";

const NOW = Date.UTC(2026, 9, 9, 15, 0) / 1000;

const INVITE: ApprovalCard = {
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

const EMAIL: ApprovalCard = {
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

it("rows carry no Answer; the open card keeps it; a row with no figure still says its kind", async () => {
  const engine = new FakeEngine();
  for (const card of [INVITE, EMAIL]) engine.cards.set(card.id, structuredClone(card));
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const open = await screen.findByRole("region", { name: INVITE.summary });
  // The open card, with no figure, is an Answer on its top line.
  expect(open.querySelector("[data-card-top]")).toHaveTextContent("Answer");

  // Every need a row: close the open one with Escape.
  act(() => open.focus());
  await user.keyboard("{Escape}");
  await waitFor(() => expect(screen.queryByRole("region", { name: INVITE.summary })).toBeNull());
  const list = screen.getByRole("region", { name: "What needs you" });
  const rows = within(list).getAllByRole("button", { name: /^(Invite|Email)/ });
  expect(rows).toHaveLength(2);
  for (const row of rows) expect(row).not.toHaveTextContent("Answer");
  const invite = within(list).getByRole("button", { name: rowOf(INVITE.summary) });
  // R120: its printed title, then its state, which says its kind.
  expect(invite).toHaveAccessibleName(/, needs your yes$/);
});

it.each(["pending", "failed"] as const)(
  "shows engine detail for unresolved %s twins under the short row title",
  async (status) => {
    const engine = new FakeEngine();
    const first: ApprovalCard = {
      ...EMAIL,
      status,
      stuck: status === "failed",
      id: "twin-one",
      row_title: "Email Sam",
      row_detail: "Pricing for Q4 · 1 of 2",
    };
    const second: ApprovalCard = {
      ...first,
      id: "twin-two",
      proposed_at: NOW - 700,
      row_detail: "Pricing for Q4 · 2 of 2",
    };
    engine.cards.set(first.id, first);
    engine.cards.set(second.id, second);
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    const open = await screen.findByRole("region", { name: EMAIL.summary });
    act(() => open.focus());
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("region", { name: EMAIL.summary })).toBeNull());
    const list = screen.getByRole("region", { name: "What needs you" });
    expect(within(list).getByText("Pricing for Q4 · 1 of 2")).toBeVisible();
    expect(within(list).getByText("Pricing for Q4 · 2 of 2")).toBeVisible();
    expect(within(list).getAllByRole("button", { name: /^Email Sam,/ })).toHaveLength(2);
  },
);

it("the open card closes back to its row from its own Close card key, as Escape does", async () => {
  const engine = new FakeEngine();
  for (const card of [INVITE, EMAIL]) engine.cards.set(card.id, structuredClone(card));
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const open = await screen.findByRole("region", { name: INVITE.summary });
  const key = within(open).getByRole("button", { name: "Close card" });
  expect(open.querySelector("[data-card-top]")).toContainElement(key);

  await user.click(key);
  await waitFor(() => expect(screen.queryByRole("region", { name: INVITE.summary })).toBeNull());
  const list = screen.getByRole("region", { name: "What needs you" });
  const row = within(list).getByRole("button", { name: rowOf(INVITE.summary) });
  await waitFor(() => expect(row).toHaveFocus());
  expect(within(list).getAllByRole("button", { name: /^(Invite|Email)/ })).toHaveLength(2);
});
