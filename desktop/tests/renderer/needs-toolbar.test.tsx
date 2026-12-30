// Needs you's mutually exclusive lifecycle tabs, queue stepper, safe batch send, and urgent alerts.
import { act, screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { draftWords } from "../../src/renderer/app/needs/NeedsToolbar";
import { atlasWork } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";
import { EMAIL, INVITE, NOW, TO_THE_LIST } from "./approvals-world";

const SECOND_EMAIL: ApprovalCard = {
  ...EMAIL,
  id: "card-email-2",
  session_id: "session-8",
  summary: "Email to priya@acme.com: Q3 rollout",
  body: {
    kind: "email.send",
    email: {
      to: ["priya@acme.com"],
      cc: [],
      bcc: [],
      subject: "Q3 rollout",
      body: "Hi Priya,\n\nReady to roll out Thursday.",
      thread_id: "t-rollout",
    },
  },
  proposed_at: NOW - 300,
};

it("steps through queued items with the header stepper and hides the tab bar when nothing is set aside or done", async () => {
  const engine = new FakeEngine();
  engine.cards.set(INVITE.id, structuredClone(INVITE));
  engine.cards.set(EMAIL.id, structuredClone(EMAIL));
  atlasWork(engine, "work-linear", {
    title: "Atlas stopped watching Linear",
    stuck: { fix: "try_again", reason: "Linear sync timed out." },
    needs_you: true,
    scheduled_at: NOW + 60,
  });

  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);

  await screen.findByRole("region", { name: "Atlas stopped watching Linear" });
  expect(screen.queryByRole("tablist", { name: "Filter Needs you" })).toBeNull();
  expect(screen.queryByRole("tab", { name: /^Stopping/ })).toBeNull();
  expect(screen.queryByRole("tab", { name: /^Approvals/ })).toBeNull();
  expect(screen.queryByRole("tab", { name: /^Questions/ })).toBeNull();

  // The arrows go through the queue; the head holds only what waits.
  expect(screen.getByText(/^1 blocked · 2 to approve$/)).toBeInTheDocument();
  act(() => (document.activeElement as HTMLElement | null)?.blur());
  await user.keyboard("{ArrowRight}");
  await screen.findByRole("region", { name: INVITE.summary });
});

it("shows only All, Set aside, and Done tabs once items exist outside the waiting queue", async () => {
  const engine = new FakeEngine();
  engine.cards.set(INVITE.id, structuredClone(INVITE));
  engine.cards.set(EMAIL.id, structuredClone(EMAIL));

  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);

  const openCard = await screen.findByRole("region", { name: INVITE.summary });
  expect(screen.queryByRole("tablist", { name: "Filter Needs you" })).toBeNull();

  await user.click(within(openCard).getByRole("button", { name: "Not now" }));

  const tabs = await screen.findByRole("tablist", { name: "Filter Needs you" });
  expect(
    within(tabs)
      .getAllByRole("tab")
      .map((tab) => tab.textContent),
  ).toEqual(["All 1", "Set aside 1"]);
  expect(within(tabs).queryByRole("tab", { name: /^Stopping/ })).toBeNull();
  expect(within(tabs).queryByRole("tab", { name: /^Approvals/ })).toBeNull();
  expect(within(tabs).queryByRole("tab", { name: /^Questions/ })).toBeNull();

  await user.click(within(tabs).getByRole("tab", { name: /^Set aside/ }));
  const aside = await screen.findByRole("region", { name: /^Set aside/ });
  expect(aside).toHaveTextContent(INVITE.summary);
  expect(screen.queryByRole("region", { name: EMAIL.summary })).toBeNull();

  await user.click(within(tabs).getByRole("tab", { name: /^All/ }));
  await screen.findByRole("region", { name: EMAIL.summary });
});

it("batch-sends only safe everyday drafts and never click-only cards even without lifecycle tabs", async () => {
  const engine = new FakeEngine();
  engine.cards.set(INVITE.id, { ...structuredClone(INVITE), proposed_at: NOW });
  engine.cards.set(EMAIL.id, { ...structuredClone(EMAIL), group: "mail" });
  engine.cards.set(SECOND_EMAIL.id, { ...structuredClone(SECOND_EMAIL), group: "mail" });
  engine.cards.set(TO_THE_LIST.id, structuredClone(TO_THE_LIST));

  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);

  expect(screen.queryByRole("tablist", { name: "Filter Needs you" })).toBeNull();
  await user.click(await screen.findByRole("button", { name: "Send 2 emails" }));
  await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Send 2" }));

  // Each is decided on its own, as its own Send decides it: together they are no group.
  await waitFor(() => expect(engine.decisions).toHaveLength(2));
  expect(engine.decisions.map((one) => one.approval_id).sort()).toEqual(
    [EMAIL.id, SECOND_EMAIL.id].sort(),
  );
  expect(engine.decisions.every((one) => one.decision === "approve" && one.by === "pressed")).toBe(
    true,
  );
  expect(engine.requests.some((one) => one.method === "approval.decide_all")).toBe(false);
});

it("says what one press would send, by what each is", () => {
  const part = (kind: ApprovalCard["kind"]) => ({ kind });
  expect(draftWords([part("email.send"), part("email.send"), part("slack.send")])).toBe(
    "2 emails and 1 Slack message",
  );
  expect(draftWords([part("email.send"), part("slack.send"), part("slack.send")])).toBe(
    "1 email and 2 Slack messages",
  );
  expect(draftWords([part("slack.send"), part("slack.send")])).toBe("2 Slack messages");
});

it("surfaces urgent completed findings in Needs you under Now", async () => {
  const engine = new FakeEngine();
  atlasWork(engine, "work-claude", {
    title: "Claude paused paid access after a failed $200 renewal",
    urgency: "now",
    communication: "Anthropic confirmed paid features are paused until billing is updated.",
    scheduled_at: NOW,
  });

  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);

  const card = await screen.findByRole("region", {
    name: "Claude paused paid access after a failed $200 renewal",
  });
  expect(card).toHaveTextContent(
    "Anthropic confirmed paid features are paused until billing is updated.",
  );
});
