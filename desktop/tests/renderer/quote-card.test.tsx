// The Quote card, in the chat and on the Approvals page: a Sales quote for Atlas's own work, each
// step with how many at most, the price each and the most it can cost, the "up to" total, the
// rep's Atlas balance, what Pay and start sets aside and what it leaves (held back too); Pay and
// start a click only, held back with its reason past the balance; Change in words; and once the
// work is done, the receipt: found of quoted, misses free, total charged, returned and the
// balance now, with no status line however the work ended (.scratch/card-system/spec.md decision
// 5); and for a campaign Atlas runs, the mailbox it sends from, its sequence and the footer every email
// ends with.
import { act, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { hear, UNDO_MS } from "../../src/renderer/store/voice";
import { FakeEngine } from "./fake-engine";
import {
  CAMPAIGN_QUOTE,
  EMAILS_QUOTE,
  HELD_BACK,
  holdBack,
  PAUSED_RECEIPT,
  PROSPECTING_QUOTE,
  QUOTE_CARD,
  RECEIPT,
  settleQuote,
  STOPPED_RECEIPT,
  TWO_HUNDRED_QUOTE,
} from "./fake-quotes";
import { engineDoes, openSessionPage, openSettled } from "./open-session";
import { openMainWindow, railTo } from "./open-main-window";

const card = () => screen.getByRole("region", { name: QUOTE_CARD.summary });
/** Row `n` of `table` (0 is its head). */
const rowOf = (table: HTMLElement, n: number) =>
  within(table).getAllByRole("row")[n] as HTMLElement;
const cells = (row: HTMLElement) =>
  within(row)
    .getAllByRole("cell")
    .map((cell) => cell.textContent);

async function proposed(engine: FakeEngine, proposing: ApprovalCard = QUOTE_CARD) {
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "Find these people's work emails{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.toolStart("call-1", "sales_quote", {});
    run.toolComplete("call-1", "sales_quote", true, "Proposed: waits for Pay and start.");
    run.proposeCard("call-1", { ...proposing, place: "chat", session_id: run.sessionId });
    run.complete("Here's what it costs.");
  });
  return { ...opened, run };
}

describe("the Quote card", () => {
  it("shows each step, the up-to total and the balance, with Pay and start, Change and Deny", async () => {
    await proposed(new FakeEngine());

    // Its top line names Atlas, whose own work it pays for.
    expect(card()).toHaveTextContent(/^Atlas/);
    expect(card()).toHaveTextContent("For The 25 people you listed");
    const table = within(card()).getByRole("table", { name: "What it costs" });
    expect(cells(rowOf(table, 1))).toEqual([
      "Find work emails",
      "Up to 25",
      "$0.001 each",
      "$0.025",
    ]);
    expect(rowOf(table, 2)).toHaveTextContent("Up to$0.025");
    expect(card()).toHaveTextContent("Atlas balance $1,000.00");
    expect(card()).toHaveTextContent("Set aside $0.03");
    expect(card()).toHaveTextContent("Left after $999.97");
    for (const name of ["Pay and start", "Change", "Deny"])
      expect(within(card()).getByRole("button", { name })).toBeEnabled();
    expect(within(card()).queryByRole("button", { name: "Edit" })).toBeNull();
  });

  it("lists finding companies, people, emails and phones, and research and writing as free", async () => {
    await proposed(new FakeEngine(), { ...QUOTE_CARD, quote: PROSPECTING_QUOTE });

    const table = within(card()).getByRole("table", { name: "What it costs" });
    expect([1, 2, 3, 4, 5].map((n) => cells(rowOf(table, n)))).toEqual([
      ["Find companies", "Up to 100", "$0.001 each", "$0.10"],
      ["Find people", "Up to 200", "$0.001 each", "$0.20"],
      ["Find work emails", "Up to 200", "$0.001 each", "$0.20"],
      ["Find phones", "Up to 50", "$0.001 each", "$0.05"],
      ["Research and writing", "Up to 200", "Free", "$0.00"],
    ]);
    expect(rowOf(table, 6)).toHaveTextContent("Up to$0.55");
  });

  it("names the mailbox a campaign sends from, its sequence, and previews the footer", async () => {
    await proposed(new FakeEngine(), { ...QUOTE_CARD, quote: CAMPAIGN_QUOTE });

    expect(card()).toHaveTextContent("From dana@acme.com: 3 emails to each person over 14 days");
    const footer = within(card()).getByRole("group", { name: "Every email ends with" });
    expect(within(footer).getByText("Acme Inc · 1 Main St, Springfield, IL 62701")).toBeVisible();
    expect(
      within(footer).getByText('Not interested? Reply "stop" and I won\'t email again.'),
    ).toBeVisible();
  });

  it("shows no sender or footer for a quote that sends nothing", async () => {
    await proposed(new FakeEngine());

    expect(card()).not.toHaveTextContent("From ");
    expect(within(card()).queryByRole("group", { name: "Every email ends with" })).toBeNull();
  });

  it("Pay and start is the rep's click: it pays, with no status line", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);

    await user.click(within(card()).getByRole("button", { name: "Pay and start" }));
    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        { approval_id: QUOTE_CARD.id, decision: "approve", by: "pressed" },
      ]),
    );
    await engineDoes(() => engine.settleCard(QUOTE_CARD.id, "sent"));

    expect(card()).not.toHaveTextContent("Paying");
    expect(card()).not.toHaveTextContent("Paid");
    expect(within(card()).queryByRole("button", { name: "Pay and start" })).toBeNull();
  });

  it("holds Pay and start back with its reason when the most it can cost is past the balance", async () => {
    const reason = "That's more than your Atlas balance of $1,000.00: ask Atlas for fewer.";
    await proposed(new FakeEngine(), {
      ...QUOTE_CARD,
      quote: {
        ...EMAILS_QUOTE,
        maximum_micro_usd: 1_200_000_000,
        set_aside_micro_usd: 1_200_000_000,
        left_after_micro_usd: -200_000_000,
        held_back: reason,
      },
    });

    expect(within(card()).getByRole("button", { name: "Pay and start" })).toBeDisabled();
    expect(card()).toHaveTextContent(reason);
    expect(card()).toHaveTextContent("Left after -$200.00");
  });

  it.each([
    ["it is a day old", HELD_BACK.aDayOld],
    ["its prices have changed", HELD_BACK.pricesChanged],
    ["the balance has gone down since and no longer covers it", HELD_BACK.noLongerCovered],
  ])("holds Pay and start back saying why when %s, and Change still asks", async (_, reason) => {
    await proposed(new FakeEngine(), {
      ...QUOTE_CARD,
      quote: { ...EMAILS_QUOTE, held_back: reason },
    });

    expect(within(card()).getByRole("button", { name: "Pay and start" })).toBeDisabled();
    expect(card()).toHaveTextContent(reason);
    expect(within(card()).getByRole("button", { name: "Change" })).toBeEnabled();
    expect(card()).toHaveTextContent("Left after $999.97");
  });

  it("a quote that goes stale while it shows holds Pay and start back as it happens", async () => {
    const engine = new FakeEngine();
    await proposed(engine);
    expect(within(card()).getByRole("button", { name: "Pay and start" })).toBeEnabled();

    await engineDoes(() => holdBack(engine, QUOTE_CARD.id, HELD_BACK.aDayOld));

    expect(within(card()).getByRole("button", { name: "Pay and start" })).toBeDisabled();
    expect(card()).toHaveTextContent(HELD_BACK.aDayOld);
  });

  it("Change in words shows the quote priced afresh, waiting for Pay and start, with Undo", async () => {
    const engine = new FakeEngine();
    engine.revisions.rewrite = (shown) => ({
      ...shown,
      summary: "Find work emails, up to 200",
      quote: TWO_HUNDRED_QUOTE,
    });
    const { user } = await proposed(engine);

    await user.click(within(card()).getByRole("button", { name: "Change" }));
    await user.type(
      within(card()).getByRole("textbox", { name: "What should change?" }),
      "Make it 200 people{Enter}",
    );

    const revised = await screen.findByRole("region", { name: "Find work emails, up to 200" });
    const table = within(revised).getByRole("table", { name: "What it costs" });
    expect(cells(rowOf(table, 1))).toEqual([
      "Find work emails",
      "Up to 200",
      "$0.001 each",
      "$0.20",
    ]);
    expect(revised).toHaveTextContent("For 200 heads of sales");
    expect(revised).toHaveTextContent("Changed. It waits for your yes.");
    expect(within(revised).getByRole("button", { name: "Pay and start" })).toBeEnabled();
    await user.click(within(revised).getByRole("button", { name: "Undo" }));
    expect(await screen.findByRole("region", { name: QUOTE_CARD.summary })).toHaveTextContent(
      "Up to 25",
    );
  });

  it("Change asks what to change, in the rep's words", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);

    await user.click(within(card()).getByRole("button", { name: "Change" }));
    await user.type(
      within(card()).getByRole("textbox", { name: "What should change?" }),
      "Make it 200 people{Enter}",
    );

    await waitFor(() =>
      expect(engine.revisions.asked).toMatchObject([
        { approval_id: QUOTE_CARD.id, words: "Make it 200 people" },
      ]),
    );
  });

  // Verification 2026-11-07 (D2 bug 13): the quote's Change box suggested "Say Thursday instead",
  // a meeting's change; it suggests a change a quote takes.
  it("Change suggests a change a quote takes, not a meeting's", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);

    await user.click(within(card()).getByRole("button", { name: "Change" }));

    const box = within(card()).getByRole("textbox", { name: "What should change?" });
    expect(box).toHaveAttribute("placeholder", "Say fewer people, or 3 months instead");
  });

  it("once the work is done, it shows the receipt", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);
    await user.click(within(card()).getByRole("button", { name: "Pay and start" }));
    await engineDoes(() => engine.settleCard(QUOTE_CARD.id, "sent"));

    await engineDoes(() => settleQuote(engine, QUOTE_CARD.id, RECEIPT));
    // Its one status is the settled line's.
    expect(within(card()).getByRole("status")).toHaveTextContent("Paid");
    await openSettled(card());

    const table = within(card()).getByRole("table", { name: "What it found" });
    expect(cells(rowOf(table, 1))).toEqual(["Find work emails", "15 of 25 found", "$0.015"]);
    expect(card()).toHaveTextContent("10 not found, free");
    expect(card()).toHaveTextContent("Charged $0.02");
    expect(card()).toHaveTextContent("Returned $0.01");
    expect(card()).toHaveTextContent("Atlas balance now $999.98");
    expect(within(card()).queryByRole("table", { name: "What it costs" })).toBeNull();
  });

  it("once paid and done, a receipt card follows: what it charged from the Atlas balance", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);
    await user.click(within(card()).getByRole("button", { name: "Pay and start" }));
    await engineDoes(() => engine.settleCard(QUOTE_CARD.id, "sent"));
    // While its work runs there is no receipt yet.
    expect(screen.queryByRole("region", { name: "Receipt" })).toBeNull();

    await engineDoes(() => settleQuote(engine, QUOTE_CARD.id, RECEIPT));

    const receipt = screen.getByRole("region", { name: "Receipt" });
    expect(within(receipt).getByRole("heading")).toHaveTextContent("Find work emails, up to 25");
    expect(receipt).toHaveTextContent("Paid $0.02 · Atlas balance");
    expect(within(receipt).queryByRole("link")).toBeNull();
  });

  it("a quote that charged nothing has no receipt card", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);
    await user.click(within(card()).getByRole("button", { name: "Pay and start" }));
    await engineDoes(() => engine.settleCard(QUOTE_CARD.id, "sent"));

    await engineDoes(() =>
      settleQuote(engine, QUOTE_CARD.id, { ...RECEIPT, charged_micro_usd: 0, lines: [] }),
    );

    expect(within(card()).getByRole("status")).toHaveTextContent("Paid");
    expect(screen.queryByRole("region", { name: "Receipt" })).toBeNull();
  });

  it("once its work stopped, the receipt keeps what was found, with no status line", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);
    await user.click(within(card()).getByRole("button", { name: "Pay and start" }));
    await engineDoes(() => engine.settleCard(QUOTE_CARD.id, "sent"));

    await engineDoes(() => settleQuote(engine, QUOTE_CARD.id, STOPPED_RECEIPT));
    // Its one status is the settled line's.
    expect(within(card()).getByRole("status")).toHaveTextContent("Paid");
    await openSettled(card());

    const table = within(card()).getByRole("table", { name: "What it found" });
    expect(cells(rowOf(table, 1))).toEqual(["Find work emails", "3 of 25 found", "$0.003"]);
    expect(card()).not.toHaveTextContent("Stopped before it finished");
    expect(card()).toHaveTextContent("Returned $0.03");
  });

  it("once Atlas's lookups paused, the receipt shows what was found, with no status line", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);
    await user.click(within(card()).getByRole("button", { name: "Pay and start" }));
    await engineDoes(() => engine.settleCard(QUOTE_CARD.id, "sent"));

    await engineDoes(() => settleQuote(engine, QUOTE_CARD.id, PAUSED_RECEIPT));
    // Its one status is the settled line's.
    expect(within(card()).getByRole("status")).toHaveTextContent("Paid");
    await openSettled(card());

    const table = within(card()).getByRole("table", { name: "What it found" });
    expect(cells(rowOf(table, 1))).toEqual(["Find work emails", "2 of 25 found", "$0.002"]);
    expect(card()).not.toHaveTextContent(PAUSED_RECEIPT.paused ?? "");
  });

  it("a spoken approve on Approvals says it needs a click and pays nothing", async () => {
    const engine = new FakeEngine();
    engine.cards.set(QUOTE_CARD.id, structuredClone(QUOTE_CARD));
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    const shown = await screen.findByRole("region", { name: QUOTE_CARD.summary });

    act(() =>
      hear({ target: QUOTE_CARD.id, verb: "approve", words: "approve", at: Date.now() - UNDO_MS }),
    );

    expect(await within(shown).findByText("This one needs a click.")).toBeInTheDocument();
    await act(async () => new Promise((done) => setTimeout(done, 50)));
    expect(engine.decisions).toMatchObject([]);
  });
});
