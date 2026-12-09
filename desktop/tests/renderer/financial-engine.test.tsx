// Home's one line of money beneath the greeting, and a card's researched figure as its line.
import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";
import type { FinancialView } from "../../src/contract/generated";
import { FinancialLine } from "../../src/renderer/app/approvals/FinancialLine";
import {
  shownCategory,
  shownValue,
  WorkCategoryTag,
} from "../../src/renderer/app/approvals/CategoryTag";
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
  expect(card).toHaveTextContent("$20.25/month Save");
  expect(card).not.toHaveTextContent("About");
  expect(card).not.toHaveTextContent("In play");
  expect(card.textContent?.match(/\$20\.25/g)).toHaveLength(1);
  expect(screen.queryByText(/\$20.*rides on them/)).not.toBeInTheDocument();
  expect(within(card).queryByRole("button", { name: /^(Grow|Save)$/ })).toBeNull();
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
  expect(card).not.toHaveTextContent("Answer");
  expect(card).not.toHaveTextContent("Save");
  expect(card).not.toHaveTextContent("$");
});

it("hides unrealized in-play money on Home and appears once a financial event realizes it", async () => {
  const engine = new FakeEngine();
  engine.money.financial = {
    month: "2026-10",
    in_play: [{ book: "grow", currency: "USD", amount_cents: 50000 }],
    realized: [],
  };
  await openMainWindow({ engine });
  await screen.findByRole("heading", { level: 1 });
  expect(screen.queryByRole("group", { name: /Grow \$500/ })).toBeNull();
  expect(screen.queryByText(/\$500/)).toBeNull();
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

it("keeps an assessed Answer card an Answer even when legacy worth or an estimate is present", async () => {
  const work = {
    routine_id: null,
    category: "answer" as const,
    worth: {
      deal_id: "companies/acme.md#Acme pilot",
      amount_cents: 4_000_000,
      currency: "USD",
      book: "grow" as const,
      basis: "Acme pilot",
      how: "Acme's open deal, $40,000",
      source: "HubSpot",
      by: "atlas" as const,
    },
    estimate: {
      amount_cents: 50_000,
      currency: "USD",
      basis: "Estimate",
      how: "Old estimate",
      source: "Email",
    },
    financial: {
      status: "assessed",
      revision: 1,
      assessed_revision: 1,
      eligible: true,
      category: "answer" as const,
      amount_cents: null,
      currency: null,
      cadence: null,
      outcome_id: "o-lunch",
      assessment: null,
      error: null,
    },
  };
  const { container } = render(<WorkCategoryTag work={work} />);
  expect(container).toHaveTextContent("Answer");
  expect(container).not.toHaveTextContent("$40,000");
  expect(container).not.toHaveTextContent("$500");
  expect(shownCategory(work)).toBe("answer");
  expect(
    shownValue({ financial: work.financial, estimate: work.estimate, category: "grow" }),
  ).toBeNull();
});

it("keeps an assessed Grow card with unknown or $0 amount an Answer rather than falling back to legacy worth", async () => {
  const worth = {
    deal_id: "companies/acme.md#Acme pilot",
    amount_cents: 4_000_000,
    currency: "USD",
    book: "grow" as const,
    basis: "Acme pilot",
    how: "Acme's open deal, $40,000",
    source: "HubSpot",
    by: "atlas" as const,
  };
  for (const amount_cents of [null, 0]) {
    const work = {
      routine_id: null,
      category: "grow" as const,
      worth,
      estimate: null,
      financial: {
        status: "assessed",
        revision: 1,
        assessed_revision: 1,
        eligible: true,
        category: "grow" as const,
        amount_cents,
        currency: amount_cents === 0 ? "USD" : null,
        cadence: null,
        outcome_id: "o-unknown",
        assessment: null,
        error: null,
      },
    };
    const { container, unmount } = render(<WorkCategoryTag work={work} />);
    expect(container).toHaveTextContent("Answer");
    expect(container).not.toHaveTextContent("$40,000");
    expect(container).not.toHaveTextContent("$0");
    expect(shownCategory(work)).toBe("answer");
    unmount();
  }
});

it("How? reads what it assumes as sentences, never with '.;' between them", async () => {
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

it("marks researched estimated cards with Est. and realized cards with Realized", () => {
  const base = {
    status: "assessed",
    revision: 1,
    assessed_revision: 1,
    eligible: true,
    category: "grow" as const,
    amount_cents: 300_000,
    currency: "USD",
    cadence: "once",
    outcome_id: "o-tag",
    assessment: null,
    error: null,
  };
  const work = (
    financial: typeof base & {
      basis?: "observed" | "estimated" | "user";
      history?: {
        event_id: string;
        book: "grow" | "save";
        currency: string;
        allocation: string;
        stage: string;
        amount_cents: number;
        effective_at: number | null;
        observed_at: number;
        evidence: string[];
      }[];
    },
  ) => ({
    routine_id: null,
    category: "grow" as const,
    worth: null,
    estimate: null,
    financial,
  });

  const observed = render(
    <WorkCategoryTag work={work({ ...base, basis: "observed", history: [] })} />,
  );
  expect(observed.container).toHaveTextContent("$3,000 Grow");
  expect(observed.container).not.toHaveTextContent("Est.");
  expect(observed.container).not.toHaveTextContent("Realized");
  observed.unmount();

  const estimated = render(
    <WorkCategoryTag work={work({ ...base, basis: "estimated", history: [] })} />,
  );
  expect(estimated.container).toHaveTextContent("$3,000 Grow · Est.");
  estimated.unmount();

  const realized = render(
    <WorkCategoryTag
      work={work({
        ...base,
        basis: "estimated",
        history: [
          {
            event_id: "paid-1",
            book: "grow",
            currency: "USD",
            allocation: "full",
            stage: "received",
            amount_cents: 300_000,
            effective_at: 1_760_000_000,
            observed_at: 1_760_000_000,
            evidence: ["Paid $3,000"],
          },
        ],
      })}
    />,
  );
  expect(realized.container).toHaveTextContent("$3,000 Grow · Realized");
  expect(realized.container).not.toHaveTextContent("Est.");
  realized.unmount();

  const reversed = render(
    <WorkCategoryTag
      work={work({
        ...base,
        basis: "observed",
        history: [
          {
            event_id: "paid-1",
            book: "grow",
            currency: "USD",
            allocation: "full",
            stage: "received",
            amount_cents: 300_000,
            effective_at: 1_760_000_000,
            observed_at: 1_760_000_000,
            evidence: ["Paid $3,000"],
          },
          {
            event_id: "refund-1",
            book: "grow",
            currency: "USD",
            allocation: "full",
            stage: "reversal",
            amount_cents: -300_000,
            effective_at: 1_760_000_100,
            observed_at: 1_760_000_100,
            evidence: ["Refunded $3,000"],
          },
        ],
      })}
    />,
  );
  expect(reversed.container).toHaveTextContent("$3,000 Grow");
  expect(reversed.container).not.toHaveTextContent("Realized");
  reversed.unmount();
});
