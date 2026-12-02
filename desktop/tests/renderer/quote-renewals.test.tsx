// A renewal Quote card, which Atlas posts a week before the rep's Atlas mailboxes end: when they
// end, the months to renew them for (the engine pricing them again) and until when that keeps
// them, its yes Pay and renew, a click; once settled, the receipt's mailboxes renewed and their new
// end; withdrawn when they ended unpaid, no longer payable; and a campaign sent from the Atlas mailboxes
// the rep already has, naming them as theirs.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import {
  OWNED_CAMPAIGN_QUOTE,
  QUOTE_CARD,
  RENEWAL_QUOTE,
  RENEWAL_RECEIPT,
  settleQuote,
} from "./fake-quotes";
import { engineDoes, openSessionPage, openSettled } from "./open-session";

const RENEWAL_CARD: ApprovalCard = {
  ...QUOTE_CARD,
  id: "quote-renewal",
  summary: "Renew Atlas mailboxes, 6 for 1 month",
  quote: RENEWAL_QUOTE,
  yes_word: "Pay and renew",
};

const card = (name = RENEWAL_CARD.summary) => screen.getByRole("region", { name });
const months = () => within(card()).getByRole("group", { name: "Renew them for" });
const cells = (row: HTMLElement) =>
  within(row)
    .getAllByRole("cell")
    .map((cell) => cell.textContent);
const rows = (name: string) =>
  within(within(card()).getByRole("table", { name })).getAllByRole("row").slice(1);

async function posted(engine: FakeEngine, proposing: ApprovalCard = RENEWAL_CARD) {
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "Get me 6 mailboxes{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.toolStart("renewal-1", "atlas_mailbox_renewal", {});
    run.toolComplete("renewal-1", "atlas_mailbox_renewal", true, "Atlas proposed renewing them.");
    run.proposeCard("renewal-1", { ...proposing, session_id: run.sessionId });
    run.complete("Your 6 Atlas mailboxes end on November 9, 2026.");
  });
  return opened;
}

describe("a renewal Quote card", () => {
  it("says when the mailboxes end, the months to renew them for and until when, with Pay and renew", async () => {
    await posted(new FakeEngine());

    expect(card()).toHaveTextContent("Your 6 Atlas mailboxes end on November 9, 2026.");
    expect(rows("What it costs").map(cells)).toEqual([
      ["Atlas mailboxes", "6", "$10.00 a month", "$60.00"],
      ["Up to", "$60.00"],
    ]);
    expect(within(months()).getByRole("button", { name: "1 month" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(card()).toHaveTextContent("Renewed, they're yours until December 9, 2026.");
    expect(within(card()).getByRole("button", { name: "Pay and renew" })).toBeEnabled();
    expect(within(card()).queryByRole("button", { name: "Pay and start" })).toBeNull();
  });

  it("a months button asks the engine for the renewal priced again", async () => {
    const engine = new FakeEngine();
    const { user } = await posted(engine);

    await user.click(within(months()).getByRole("button", { name: "3 months" }));

    expect(engine.atlasMailboxes.months).toMatchObject([
      { approval_id: RENEWAL_CARD.id, months: 3 },
    ]);
    await waitFor(() =>
      expect(rows("What it costs").map(cells)).toEqual([
        ["Atlas mailboxes", "6", "$10.00 a month", "$180.00"],
        ["Up to", "$180.00"],
      ]),
    );
  });

  it("Pay and renew is the rep's click; once settled the receipt shows them renewed and their new end", async () => {
    const engine = new FakeEngine();
    const { user } = await posted(engine);

    await user.click(within(card()).getByRole("button", { name: "Pay and renew" }));
    await waitFor(() => expect(engine.decisions).toHaveLength(1));
    await engineDoes(() => engine.settleCard(RENEWAL_CARD.id, "sent"));
    expect(card()).not.toHaveTextContent("Paid");
    await engineDoes(() => settleQuote(engine, RENEWAL_CARD.id, RENEWAL_RECEIPT));
    await openSettled(card());

    expect(engine.decisions).toMatchObject([
      { approval_id: RENEWAL_CARD.id, decision: "approve", by: "pressed" },
    ]);
    expect(rows("What it found").map(cells)).toEqual([
      ["Atlas mailboxes", "6 of 6 renewed", "$60.00"],
    ]);
    expect(card()).toHaveTextContent("Your Atlas mailboxes are yours until December 9, 2026.");
    expect(card()).toHaveTextContent("For your 6 Atlas mailboxes");
  });

  it("withdrawn when the mailboxes ended unpaid, it can no longer be paid", async () => {
    const engine = new FakeEngine();
    await posted(engine);

    await engineDoes(() => {
      const shown = engine.cards.get(RENEWAL_CARD.id);
      if (!shown) throw new Error("no renewal quote");
      const withdrawn = {
        ...shown,
        status: "dismissed" as const,
        problem: "Your Atlas mailboxes ended before this was paid.",
      };
      engine.cards.set(shown.id, withdrawn);
      engine.publish(shown.session_id, "approval.update", { card: structuredClone(withdrawn) });
    });

    expect(within(card()).queryByRole("button", { name: "Pay and renew" })).toBeNull();
  });
});

describe("a campaign Atlas runs from the Atlas mailboxes the rep already has", () => {
  it("names them as the rep's, and buys none", async () => {
    const owned: ApprovalCard = {
      ...QUOTE_CARD,
      id: "quote-owned",
      summary: "Find work emails, up to 200",
      quote: OWNED_CAMPAIGN_QUOTE,
    };
    await posted(new FakeEngine(), owned);

    expect(card(owned.summary)).toHaveTextContent(
      "From your 4 Atlas mailboxes: 2 emails to each person over 4 days",
    );
    expect(within(card(owned.summary)).queryByRole("group", { name: /mailboxes for/ })).toBeNull();
    expect(
      within(card(owned.summary)).getByRole("button", { name: "Pay and start" }),
    ).toBeEnabled();
  });
});
