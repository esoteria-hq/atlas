// Needs you's minimal filter bar, queue stepper, safe batch send, and urgent alert routing.
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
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

it("steps through queued items with the header stepper and filters with tabs", async () => {
  const engine = new FakeEngine();
  engine.cards.set(INVITE.id, structuredClone(INVITE));
  engine.cards.set(EMAIL.id, structuredClone(EMAIL));
  atlasWork(engine, "work-linear", {
    title: "Atlas stopped watching Linear",
    stuck_reason: "Linear sync timed out.",
    stuck_fix: "try_again",
    needs_you: true,
    scheduled_at: NOW + 60,
  });

  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);

  await screen.findByRole("region", { name: "Atlas stopped watching Linear" });
  const stepper = screen.getByRole("group", { name: "Queue navigation" });
  expect(stepper).toHaveTextContent("1 / 3");

  await user.click(within(stepper).getByRole("button", { name: "Next item" }));
  await screen.findByRole("region", { name: INVITE.summary });
  expect(stepper).toHaveTextContent("2 / 3");

  const tabs = screen.getByRole("tablist", { name: "Filter Needs you" });
  await user.click(within(tabs).getByRole("tab", { name: /^Stopping/ }));
  await screen.findByRole("region", { name: "Atlas stopped watching Linear" });
  expect(screen.queryByRole("button", { name: /Email to sam/ })).toBeNull();

  await user.click(within(tabs).getByRole("tab", { name: /^Approvals/ }));
  await screen.findByRole("region", { name: INVITE.summary });
  expect(screen.queryByRole("region", { name: "Atlas stopped watching Linear" })).toBeNull();
});

it("batch-sends only safe everyday drafts and never click-only cards", async () => {
  const engine = new FakeEngine();
  engine.cards.set(EMAIL.id, structuredClone(EMAIL));
  engine.cards.set(SECOND_EMAIL.id, structuredClone(SECOND_EMAIL));
  engine.cards.set(TO_THE_LIST.id, structuredClone(TO_THE_LIST));

  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);

  const sendAll = await screen.findByRole("button", { name: "Send 2 drafts" });
  await user.click(sendAll);

  await waitFor(() => {
    const batch = engine.requests.find((request) => request.method === "approval.decide_all");
    expect(batch).toBeDefined();
    const params = batch?.params as { cards: { approval_id: string }[]; decision: string };
    expect(params.decision).toBe("approve");
    expect(params.cards.map((card) => card.approval_id).sort()).toEqual(
      [EMAIL.id, SECOND_EMAIL.id].sort(),
    );
  });
});

it("surfaces urgent completed findings in Needs you under Stopping Atlas", async () => {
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
