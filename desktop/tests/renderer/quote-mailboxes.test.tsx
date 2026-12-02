// A Quote card buying Atlas mailboxes: their line and their domains' at the price each a month and
// a year, the 1, 3 and 12 months buttons asking the engine (approval.quote_months) and the card
// showing the total it priced again, months said in words shown as chosen, a refused change
// saying why; a campaign sent from them, saying how many send it, and once paid how many of them
// are ready while they are getting ready, until every one is; and once settled, the receipt's
// mailboxes bought and the day they end.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import {
  MAILBOX_CAMPAIGN_QUOTE,
  MAILBOX_QUOTE,
  MAILBOX_RECEIPT,
  QUOTE_CARD,
  mailboxesReady,
  settleQuote,
} from "./fake-quotes";
import { engineDoes, openSessionPage, openSettled } from "./open-session";

const MAILBOX_CARD: ApprovalCard = {
  ...QUOTE_CARD,
  id: "quote-mailboxes",
  summary: "Atlas mailboxes, 6 for 1 month; Mailbox domains, 3",
  quote: MAILBOX_QUOTE,
};

const card = () => screen.getByRole("region", { name: MAILBOX_CARD.summary });
const months = () => within(card()).getByRole("group", { name: "Keep the mailboxes for" });
const cells = (row: HTMLElement) =>
  within(row)
    .getAllByRole("cell")
    .map((cell) => cell.textContent);
const rows = (name: string) =>
  within(within(card()).getByRole("table", { name })).getAllByRole("row").slice(1);

async function proposed(engine: FakeEngine, proposing: ApprovalCard = MAILBOX_CARD) {
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "Get me 6 mailboxes{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.toolStart("call-1", "sales_quote", {});
    run.toolComplete("call-1", "sales_quote", true, "Proposed: waits for Pay and start.");
    run.proposeCard("call-1", { ...proposing, session_id: run.sessionId });
    run.complete("Here's what they cost.");
  });
  return opened;
}

describe("a Quote card buying Atlas mailboxes", () => {
  it("prices the mailboxes a month and their domains a year, with 1 month chosen", async () => {
    await proposed(new FakeEngine());

    expect(rows("What it costs").map(cells)).toEqual([
      ["Atlas mailboxes", "6", "$10.00 a month", "$60.00"],
      ["Mailbox domains", "3", "$15.00 a year", "$45.00"],
      ["Up to", "$105.00"],
    ]);
    const pressed = within(months())
      .getAllByRole("button")
      .map((button) => [button.textContent, button.getAttribute("aria-pressed")]);
    expect(pressed).toEqual([
      ["1 month", "true"],
      ["3 months", "false"],
      ["12 months", "false"],
    ]);
    expect(card()).toHaveTextContent("Left after $895.00");
  });

  it("a months button asks the engine, and the card shows the total it priced again", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);

    await user.click(within(months()).getByRole("button", { name: "12 months" }));

    expect(engine.atlasMailboxes.months).toMatchObject([
      { approval_id: MAILBOX_CARD.id, months: 12 },
    ]);
    await waitFor(() =>
      expect(rows("What it costs").map(cells)).toEqual([
        ["Atlas mailboxes", "6", "$10.00 a month", "$720.00"],
        ["Mailbox domains", "3", "$15.00 a year", "$45.00"],
        ["Up to", "$765.00"],
      ]),
    );
    expect(within(months()).getByRole("button", { name: "12 months" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(card()).toHaveTextContent("Left after $235.00");
  });

  it("shows months said in words as chosen, none of the buttons pressed", async () => {
    await proposed(new FakeEngine(), {
      ...MAILBOX_CARD,
      quote: { ...MAILBOX_QUOTE, mailboxes: { count: 6, months: 6 } },
    });

    expect(months()).toHaveTextContent("6 months");
    for (const button of within(months()).getAllByRole("button"))
      expect(button).toHaveAttribute("aria-pressed", "false");
  });

  it("says why when the engine refuses the months", async () => {
    const engine = new FakeEngine();
    engine.atlasMailboxes.refusal = "Keep Atlas mailboxes for a whole number of months, 1 or more.";
    const { user } = await proposed(engine);

    await user.click(within(months()).getByRole("button", { name: "3 months" }));

    expect(await within(card()).findByRole("alert")).toHaveTextContent(
      "Keep Atlas mailboxes for a whole number of months, 1 or more.",
    );
  });

  it("once settled, the receipt shows the mailboxes bought and the day they end", async () => {
    const engine = new FakeEngine();
    await proposed(engine);

    await engineDoes(() => settleQuote(engine, MAILBOX_CARD.id, MAILBOX_RECEIPT));
    await openSettled(card());

    expect(rows("What it found").map(cells)).toEqual([
      ["Atlas mailboxes", "6 of 6 bought", "$60.00"],
      ["Mailbox domains", "3 of 3 bought", "$45.00"],
    ]);
    expect(card()).toHaveTextContent("Your Atlas mailboxes are yours until November 9, 2026.");
    expect(within(card()).queryByRole("group", { name: "Keep the mailboxes for" })).toBeNull();
  });

  it("once settled after a months choice, it says no status, never after the rep's edits", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);
    await user.click(within(months()).getByRole("button", { name: "3 months" }));
    await waitFor(() => expect(rows("What it costs")[2]).toHaveTextContent("Up to$225.00"));

    await engineDoes(() => {
      // Even were it called edited, as the engine once called a months choice.
      const chosen = engine.cards.get(MAILBOX_CARD.id);
      if (chosen) engine.cards.set(MAILBOX_CARD.id, { ...chosen, edited: true });
      settleQuote(engine, MAILBOX_CARD.id, MAILBOX_RECEIPT);
    });
    expect(within(card()).getByRole("status")).toHaveTextContent("Paid");
    await openSettled(card());

    expect(within(card()).getAllByRole("status")).toHaveLength(1);
    expect(card()).not.toHaveTextContent("after your edits");
  });

  it("a campaign Atlas runs from them says how many send it, and once paid that they are getting ready", async () => {
    const engine = new FakeEngine();
    const campaign: ApprovalCard = { ...MAILBOX_CARD, quote: MAILBOX_CAMPAIGN_QUOTE };
    await proposed(engine, campaign);

    expect(card()).toHaveTextContent(
      "From 6 Atlas mailboxes: 3 emails to each person over 14 days",
    );
    expect(card()).not.toHaveTextContent(/getting ready/);

    await engineDoes(() => mailboxesReady(engine, MAILBOX_CARD.id, 0));
    expect(card()).toHaveTextContent(
      "Your Atlas mailboxes are getting ready: 0 of 6 are ready, and nothing is sent from them until every one is.",
    );

    await engineDoes(() => mailboxesReady(engine, MAILBOX_CARD.id, 2));
    expect(card()).toHaveTextContent("getting ready: 2 of 6 are ready");

    await engineDoes(() => mailboxesReady(engine, MAILBOX_CARD.id, 6));
    expect(card()).toHaveTextContent("Your Atlas mailboxes are ready to send.");
    expect(card()).not.toHaveTextContent(/getting ready/);
  });
});
