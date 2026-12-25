// Click-to-Send 5s Undo default, live countdown across single/group/batch sends, and Sent on your
// yes receipt.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import {
  pressUndoMs,
  setPressUndoMs,
  UNDO_MS,
  UNDO_SEND_KINDS,
  undoFor,
} from "../../src/renderer/store/voice";
import { EMAIL, INVITE, NOW } from "./approvals-world";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";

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

const CAMPAIGN_SEND: ApprovalCard = {
  ...EMAIL,
  id: "card-campaign",
  kind: "instantly.send",
  yes_word: "Launch",
  summary: "Launch Midwest Logistics campaign",
};

const initialPressUndoMs = pressUndoMs();

afterEach(() => {
  vi.useRealTimers();
  setPressUndoMs(0);
});

describe("Click-to-Send 5s Undo", () => {
  it("defaults to UNDO_MS (5s) in production and covers outbound sends including campaigns", () => {
    expect(initialPressUndoMs).toBe(UNDO_MS);
    expect(UNDO_SEND_KINDS.has("email.send")).toBe(true);
    expect(UNDO_SEND_KINDS.has("slack.send")).toBe(true);
    expect(UNDO_SEND_KINDS.has("imessage.send")).toBe(true);
    expect(UNDO_SEND_KINDS.has("browser.send")).toBe(true);
    expect(UNDO_SEND_KINDS.has("instantly.send")).toBe(true);

    setPressUndoMs(UNDO_MS);
    expect(
      undoFor({
        target: CAMPAIGN_SEND.id,
        verb: "approve",
        words: "Launch",
        at: Date.now(),
        pressed: true,
        submission: { reviewedCard: CAMPAIGN_SEND },
      }),
    ).toBe(UNDO_MS);
  });

  it("holds a Needs you batch Send behind a 5s countdown with Undo before calling decide_all", async () => {
    const engine = new FakeEngine();
    engine.cards.set(INVITE.id, { ...structuredClone(INVITE), proposed_at: NOW });
    engine.cards.set(EMAIL.id, { ...structuredClone(EMAIL), group: "mail" });
    engine.cards.set(SECOND_EMAIL.id, { ...structuredClone(SECOND_EMAIL), group: "mail" });

    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    setPressUndoMs(UNDO_MS);

    await user.click(await screen.findByRole("button", { name: /^Send 2 drafts to / }));
    expect(screen.getByText(/Sending 2 in \d+ s/)).toBeInTheDocument();
    expect(engine.requests.some((r) => r.method === "approval.decide_all")).toBe(false);

    await user.click(screen.getByRole("button", { name: "Undo" }));
    expect(screen.queryByText(/Sending 2 in/)).toBeNull();
    expect(engine.requests.some((r) => r.method === "approval.decide_all")).toBe(false);
  });

  it("shows a live countdown with Undo when sending a card group", async () => {
    const engine = new FakeEngine();
    engine.cards.set("g1", { ...structuredClone(EMAIL), id: "g1", group: "morning-mail" });
    engine.cards.set("g2", { ...structuredClone(SECOND_EMAIL), id: "g2", group: "morning-mail" });

    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    setPressUndoMs(UNDO_MS);

    const group = await screen.findByRole("region", { name: /2 emails to send/i });
    await user.click(within(group).getByRole("button", { name: "Send all 2" }));
    expect(within(group).getByText(/Sending 2 in \d+ s/)).toBeInTheDocument();
    expect(engine.requests.some((r) => r.method === "approval.decide_all")).toBe(false);

    await user.click(within(group).getByRole("button", { name: "Undo" }));
    expect(within(group).queryByText(/Sending 2 in/)).toBeNull();
  });

  it("renders a Sent on your yes pill on completed outbound receipts in Action updates", async () => {
    const engine = new FakeEngine();
    engine.cards.set("sent-1", {
      ...structuredClone(EMAIL),
      id: "sent-1",
      heading: "Send Claire the pilot SOW",
      status: "sent",
      lifecycle: {
        status: "sent",
        decided_at: Date.now() / 1000 - 10,
      },
    });

    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);

    const updates = await screen.findByRole("region", { name: "Action updates" });
    await waitFor(() => expect(within(updates).getByText("Sent on your yes")).toBeInTheDocument());
    expect(updates.querySelector('[data-card-state="success"]')).not.toBeNull();
    await act(async () => undefined);
  });
});
