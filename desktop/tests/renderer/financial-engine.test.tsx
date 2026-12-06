// Home's one line of money beneath the greeting, and a card's researched figure as its line.
import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";
import type { FinancialView } from "../../src/contract/generated";
import { FinancialLine } from "../../src/renderer/app/approvals/FinancialLine";
import { FakeEngine } from "./fake-engine";
import { PRICING_DRAFT } from "./fake-execution-reviews";
import { atlasWork } from "./fake-atlas-work";
import { openMainWindow, railTo } from "./open-main-window";

it("says what was realized this month, a negative correction too, over what is in play", async () => {
  await openMainWindow({
    sources: {
      financial: async () => ({
        month: "2026-10",
        in_play: [{ book: "grow", currency: "USD", amount_cents: 80000 }],
        realized: [{ book: "save", currency: "USD", amount_cents: -2000 }],
      }),
    },
  });
  expect(
    await screen.findByRole("group", { name: "Realized this month · Save −$20" }),
  ).toBeVisible();
  expect(screen.queryByText(/^In play/)).toBeNull();
});

const RATE: FinancialView = {
  status: "assessed",
  revision: 1,
  assessed_revision: 1,
  eligible: true,
  category: "save",
  amount_cents: 2025,
  currency: "USD",
  cadence: "month",
  outcome_id: "benefit-rate",
  aggregate_cents: null,
  remaining_cents: null,
  error: null,
  assessment: {
    reason: "The researched plan costs less.",
    goal: "Reduce the subscription charge",
    success_condition: "The provider confirms the lower charge.",
    sources: ["Current plan terms"],
    assumptions: [],
    uncertainty: "The next covered invoice is unknown.",
    calculation: "20.25 each month; no supported finite billing period.",
    relevance: "",
  },
};

it("shows one precise natural-period figure and never adds a raw rate to draft totals", async () => {
  const engine = new FakeEngine();
  engine.cards.set(PRICING_DRAFT.id, { ...PRICING_DRAFT, financial: RATE });
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const card = await screen.findByRole("region", { name: PRICING_DRAFT.summary });
  // The figure and its book, the tag at the end of the card's top line.
  expect(card).toHaveTextContent("$20.25/month Save");
  expect(card).not.toHaveTextContent("About");
  expect(card).not.toHaveTextContent("In play");
  expect(card.textContent?.match(/\$20\.25/g)).toHaveLength(1);
  expect(screen.queryByText(/\$20.*rides on them/)).not.toBeInTheDocument();
  // The tag is a label: how the figure was worked out stays Atlas's own.
  expect(within(card).queryByRole("button", { name: /^(Grow|Save)$/ })).toBeNull();
  // How it was worked out is folded under the card's Details (R131), out of sight until opened.
  expect(within(card).getByText("The next covered invoice is unknown.")).not.toBeVisible();
  await railTo(user, "Home");
  expect(
    await screen.findByText(/^Atlas is (stopped on|waiting on your yes for) 1 thing/),
  ).toBeInTheDocument();
  expect(screen.queryByText(/\$20.*in play/)).not.toBeInTheDocument();
});

it("keeps a built-in brief's stuck card an Answer without money even when stale financial data offers a figure", async () => {
  const engine = new FakeEngine();
  atlasWork(engine, "pre-card", {
    title: "Premeeting notes",
    needs_you: true,
    stuck_reason: "Atlas couldn't read your calendar.",
    stuck_fix: "try_again",
    routine_id: "brief:pre",
    financial: RATE,
    category: "save",
  });
  await openMainWindow({ engine });
  const card = await screen.findByRole("region", { name: "Premeeting notes" });
  // No money and no money word: its pill says Paused alone (`pillSays`).
  expect(card).not.toHaveTextContent("Answer");
  expect(card).not.toHaveTextContent("Save");
  expect(card).not.toHaveTextContent("$");
});

it("refreshes Home's line on a financial event without an approval event", async () => {
  const engine = new FakeEngine();
  engine.money.financial = {
    month: "2026-10",
    in_play: [{ book: "grow", currency: "USD", amount_cents: 50000 }],
    realized: [],
  };
  await openMainWindow({ engine });
  expect(await screen.findByRole("group", { name: "In play · Grow $500" })).toBeVisible();
  await act(async () => {
    engine.money.financial = {
      month: "2026-10",
      in_play: [],
      realized: [{ book: "grow", currency: "USD", amount_cents: 50000 }],
    };
    for (const socket of engine.sockets)
      socket.deliver({
        jsonrpc: "2.0",
        method: "event",
        params: { type: "financial.changed", payload: { revision: 2 } },
      });
  });
  expect(
    await screen.findByRole("group", { name: "Realized this month · Grow $500" }),
  ).toBeVisible();
});

it("How? reads what it assumes as sentences, never with '.;' between them", async () => {
  // Live 2026-11-07 Assumes read "…new revenue.; 22,500 USD is…".
  const assumptions = [
    "The figure is the pilot's price.",
    "No cost is known.",
    "one rate",
    "no fee",
  ];
  const assessment = RATE.assessment && { ...RATE.assessment, assumptions };
  render(<FinancialLine value={{ ...RATE, assessment }} />);
  await userEvent.click(screen.getByRole("button", { name: "How?" }));
  expect(
    screen.getByText("The figure is the pilot's price. No cost is known. one rate; no fee"),
  ).toBeInTheDocument();
});

it("How? keeps each row's words inside its own box, however long a word in them", async () => {
  // Live 2026-11-07 a long source ran out of How?'s row into the receipt beside it.
  const long = `HubSpot: ${"Acme-pilot-pricing-".repeat(8)}`;
  const assessment = RATE.assessment && { ...RATE.assessment, sources: [long] };
  render(<FinancialLine value={{ ...RATE, assessment }} />);
  await userEvent.click(screen.getByRole("button", { name: "How?" }));
  const rows = screen.getByText(long).closest("dl");
  if (!rows) throw new Error("How? has no rows");
  expect(rows).toHaveClass("grid-cols-[auto_minmax(0,1fr)]");
  for (const words of within(rows).getAllByRole("definition")) {
    expect(words).toHaveClass("min-w-0", "[overflow-wrap:anywhere]");
  }
});
