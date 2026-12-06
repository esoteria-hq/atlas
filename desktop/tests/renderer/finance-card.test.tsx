// The Finance card, in the chat and on the Approvals page: a change in one of the rep's money apps
// (a memo on a Brex expense), with the change and what its heading doesn't already say; its yes
// or Deny only, then what the app says, or why nothing was changed.
import { act, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ApprovalCard, FinanceChange } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { engineDoes, openSessionPage, openSettled } from "./open-session";
import { openMainWindow, railTo } from "./open-main-window";

const MEMO: FinanceChange = {
  app: "Brex",
  action: "memo_set",
  lines: [
    { label: "Merchant", value: "NOBU MALIBU" },
    { label: "Amount", value: "$184.50" },
    { label: "Date", value: "2026-10-11" },
    { label: "Memo now", value: "None" },
    { label: "New memo", value: "Dinner with Acme" },
  ],
  money: { amount_minor: 18450, currency: "USD", display: "$184.50" },
  warnings: [],
  outcome: null,
};

const CARD: ApprovalCard = {
  id: "card-1",
  session_id: "session-1",
  kind: "finance.write",
  account: "priya@acme.com",
  summary: "Set the memo on NOBU MALIBU, $184.50 on 2026-10-11",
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
  browser: null,
  spend: null,
  app_action: null,
  campaign: null,
  app_launch: null,
  finance: MEMO,
  purchase: null,
  proposed_at: 1_791_558_000,
  click_only: true,
  yes_word: "Save memo",
  place: "approvals",
  category: "answer",
};

const card = () => screen.getByRole("region", { name: CARD.summary });

async function proposed(engine: FakeEngine, proposing: ApprovalCard = CARD) {
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "Add the memo{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.toolStart("call-1", "finance_change", {});
    run.toolComplete("call-1", "finance_change", true, "Proposed: waiting for the rep.");
    run.proposeCard("call-1", { ...proposing, session_id: run.sessionId });
    run.complete("It's waiting for your approval.");
  });
  return { ...opened, run };
}

describe("the Finance card", () => {
  it("shows the app and the new memo, leaving out what its heading says and what is empty", async () => {
    await proposed(new FakeEngine());

    expect(card()).toHaveTextContent(/^Brex/);
    expect(card()).toHaveTextContent("Set the memo on NOBU MALIBU, $184.50 on 2026-10-11");
    expect(card()).toHaveTextContent("New memo Dinner with Acme");
    expect(card()).not.toHaveTextContent("In Brex, priya@acme.com");
    expect(card()).not.toHaveTextContent("Merchant NOBU MALIBU");
    expect(card()).not.toHaveTextContent("Amount $184.50");
    expect(card()).not.toHaveTextContent("Memo now None");
    expect(card()).not.toHaveTextContent("Nothing changes in Brex");
  });

  it("shows the app's warnings before the rep approves", async () => {
    const warned: ApprovalCard = {
      ...CARD,
      finance: { ...MEMO, warnings: ["That's over your $100.00 limit."] },
    };
    await proposed(new FakeEngine(), warned);

    expect(card()).toHaveTextContent("That's over your $100.00 limit.");
  });

  it("is approved or denied as it stands, with no Edit", async () => {
    await proposed(new FakeEngine());

    for (const name of ["Save memo", "Deny"])
      expect(within(card()).getByRole("button", { name })).toBeEnabled();
    expect(within(card()).queryByRole("button", { name: "Edit" })).toBeNull();
  });

  it("once made shows what the app says, with a compact outcome", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);

    await user.click(within(card()).getByRole("button", { name: "Save memo" }));
    await waitFor(() => expect(engine.decisions).toHaveLength(1));
    expect(card()).not.toHaveTextContent("Doing it…");
    await engineDoes(() => engine.settleFinance("card-1", "sent", "Brex made the change."));
    await openSettled(card());

    expect(card()).not.toHaveTextContent("Done.");
    expect(card()).toHaveTextContent("Brex made the change.");
    expect(engine.decisions).toMatchObject([
      { approval_id: "card-1", decision: "approve", by: "pressed" },
    ]);
  });

  it("a change that failed keeps the failure reason on its card", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);
    await user.click(within(card()).getByRole("button", { name: "Save memo" }));
    const stale = "In Brex, its memo changed after the card was made, so nothing was changed.";

    await engineDoes(() => engine.settleFinance("card-1", "failed", null, stale));
    expect(card()).toHaveTextContent("memo changed after");
  });

  it("Deny changes nothing and says nothing", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);

    await user.click(within(card()).getByRole("button", { name: "Deny" }));

    await waitFor(() => expect(within(card()).queryByRole("button", { name: "Deny" })).toBeNull());
    expect(card()).not.toHaveTextContent("Dismissed.");
    expect(engine.decisions).toMatchObject([
      { approval_id: "card-1", decision: "dismiss", by: "pressed" },
    ]);
  });

  it("waits on the Approvals page, open there, and leaves it once its yes goes", async () => {
    const engine = new FakeEngine();
    engine.cards.set(CARD.id, structuredClone(CARD));
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);

    // Every waiting card is open on Approvals (brand v5), its app in its head.
    const open = await screen.findByRole("region", { name: CARD.summary });
    expect(open).toHaveTextContent(/^Brex/);
    expect(card()).toHaveTextContent("New memo Dinner with Acme");
    await user.click(within(card()).getByRole("button", { name: "Save memo" }));
    await act(async () => engine.settleFinance("card-1", "failed", null, "Brex said no."));

    await waitFor(() => expect(screen.queryByRole("region", { name: CARD.summary })).toBeNull());
    expect(screen.queryByText(/Not done/)).toBeNull();
  });
});
