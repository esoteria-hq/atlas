// Click-to-Send 5s Undo default, live countdown across single/group/batch sends, and Sent on your
// yes receipt.
import { screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { setPressUndoMs, UNDO_MS } from "../../src/renderer/store/voice";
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

afterEach(() => {
  vi.useRealTimers();
  setPressUndoMs(0);
});

describe("Click-to-Send 5s Undo", () => {
  it("holds a Needs you batch Send behind the 5 s note with Undo before deciding any of them", async () => {
    const engine = new FakeEngine();
    engine.cards.set(INVITE.id, { ...structuredClone(INVITE), proposed_at: NOW });
    engine.cards.set(EMAIL.id, { ...structuredClone(EMAIL), group: "mail" });
    engine.cards.set(SECOND_EMAIL.id, { ...structuredClone(SECOND_EMAIL), group: "mail" });

    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    setPressUndoMs(UNDO_MS);

    await user.click(await screen.findByRole("button", { name: "Send 2 emails" }));
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Send 2" }));
    expect(screen.getByText("Sending 2 emails.")).toBeInTheDocument();
    expect(engine.decisions).toEqual([]);

    await user.click(screen.getByRole("button", { name: /^Undo/ }));
    expect(screen.queryByText("Sending 2 emails.")).toBeNull();
    expect(await screen.findByRole("button", { name: "Send 2 emails" })).toBeEnabled();
    expect(engine.decisions).toEqual([]);
  });

  it("a card group sent whole goes to the note at once, and its Undo opens it again unsent", async () => {
    const engine = new FakeEngine();
    engine.cards.set("g1", { ...structuredClone(EMAIL), id: "g1", group: "morning-mail" });
    engine.cards.set("g2", { ...structuredClone(SECOND_EMAIL), id: "g2", group: "morning-mail" });

    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    setPressUndoMs(UNDO_MS);

    const group = await screen.findByRole("region", { name: /2 emails to send/i });
    await user.click(within(group).getByRole("button", { name: "Send all 2" }));
    expect(screen.queryByRole("region", { name: /2 emails to send/i })).toBeNull();
    expect(engine.requests.some((r) => r.method === "approval.decide_all")).toBe(false);

    await user.click(screen.getByRole("button", { name: "Undo: Sending 2" }));
    expect(await screen.findByRole("region", { name: /2 emails to send/i })).toBeVisible();
    expect(engine.requests.some((r) => r.method === "approval.decide_all")).toBe(false);
  });
});
