// Always allow next time on an expired chat card
// (`.scratch/card-parity/issues/06-always-allow-next-time.md`): an Auto Review card that expired in
// a chat with a rule offers it on its settled line; the click saves the rule, runs nothing, and the
// key turns into "Saved to your Allow rules". A failed save says so and the key stays. Words from
// the design page.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { engineDoes, openSessionPage } from "./open-session";
import { cardOf } from "./open-main-window";

const RULE = "Updating opportunity stages in Salesforce";

const REVIEWED: ApprovalCard = {
  id: "card-reviewed",
  session_id: "session-1",
  kind: "auto_review.action",
  account: "Salesforce",
  summary: "Move Acme to Negotiation",
  heading: "Allow Atlas to make changes in Salesforce?",
  status: "pending",
  edited: false,
  problem: null,
  link: null,
  email: null,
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
  proposed_at: Date.UTC(2026, 10, 2, 14, 14) / 1000,
  click_only: false,
  yes_word: "Allow once",
  no_word: "Deny",
  always_allow: true,
  auto_review: {
    reason: "Nobody asked to move Acme.",
    rule: RULE,
    review_failed: false,
    app: "Salesforce",
    lines: [{ label: "Stage", value: "Negotiation" }],
  },
  place: "approvals",
  category: "answer",
};

/** Atlas raises `card` in a chat and it expires there, as `settled` says; the card's region. */
async function expiredInChat(settled: Partial<ApprovalCard>, engine = new FakeEngine()) {
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "Move Acme along{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.proposeCard("call-1", { ...structuredClone(REVIEWED), session_id: run.sessionId });
    run.complete("It waits for you.");
  });
  await screen.findByRole("region", { name: cardOf(REVIEWED.summary) });
  await engineDoes(() => {
    const now: ApprovalCard = {
      ...structuredClone(REVIEWED),
      session_id: run.sessionId,
      status: "dismissed",
      ...settled,
    };
    engine.cards.set(REVIEWED.id, now);
    // Nobody answered it in the 30 minutes a chat card waits.
    engine.kept.set(REVIEWED.id, { drafts: null, ending: { kind: "expired", waited: 1800 } });
    engine.publish(run.sessionId, "approval.update", { card: structuredClone(now) });
  });
  const region = await screen.findByRole("region", { name: cardOf(REVIEWED.summary) });
  await within(region).findByText("Expired");
  return { ...opened, engine, shown: within(region) };
}

describe("an expired chat card that came with a rule", () => {
  it("offers Always allow next time on its line, with the card still shut", async () => {
    const { shown } = await expiredInChat({ allow_next_time: "offered" });

    expect(shown.getByRole("button", { name: "Always allow next time" })).toBeEnabled();
    expect(shown.queryByRole("heading")).toBeNull();
  });

  it("saves the rule with a click, and the key turns into Saved to your Allow rules", async () => {
    const { user, engine, shown } = await expiredInChat({ allow_next_time: "offered" });

    await user.click(shown.getByRole("button", { name: "Always allow next time" }));

    const saved = await shown.findByRole("button", { name: "Saved to your Allow rules" });
    expect(saved).toBeDisabled();
    expect(shown.queryByRole("button", { name: "Always allow next time" })).toBeNull();
    expect(engine.decisions).toEqual([
      expect.objectContaining({
        approval_id: REVIEWED.id,
        decision: "always_allow_next_time",
        by: "pressed",
      }),
    ]);
    // Nothing ran: the card stays expired.
    expect(engine.cards.get(REVIEWED.id)?.status).toBe("dismissed");
    expect(shown.getByText("Expired")).toBeVisible();
  });

  it("says a failed save and keeps the key pressable", async () => {
    const engine = new FakeEngine();
    const { user, shown } = await expiredInChat({ allow_next_time: "offered" }, engine);
    engine.decisionRefusal = "Atlas isn't connected right now.";

    await user.click(shown.getByRole("button", { name: "Always allow next time" }));

    expect(await shown.findByText("Couldn't save. Try again.")).toBeVisible();
    expect(shown.getByRole("button", { name: "Always allow next time" })).toBeEnabled();

    engine.decisionRefusal = null;
    await user.click(shown.getByRole("button", { name: "Always allow next time" }));
    await shown.findByRole("button", { name: "Saved to your Allow rules" });
    await waitFor(() => expect(shown.queryByText("Couldn't save. Try again.")).toBeNull());
  });

  it("reads Saved to your Allow rules when the rule is already saved", async () => {
    const { shown } = await expiredInChat({ allow_next_time: "saved" });

    expect(shown.getByRole("button", { name: "Saved to your Allow rules" })).toBeDisabled();
  });

  it("offers nothing on an expired card the engine gives no rule to save", async () => {
    const { shown } = await expiredInChat({ allow_next_time: null });

    expect(shown.queryByRole("button", { name: "Always allow next time" })).toBeNull();
    expect(shown.queryByRole("button", { name: "Saved to your Allow rules" })).toBeNull();
  });
});
