// A priced card says where its figure comes from under its own Details, read only.
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { FinancialView } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { PRICING_DRAFT } from "./fake-execution-reviews";
import { cardOf, openMainWindow, railTo } from "./open-main-window";

const GROW: FinancialView = {
  status: "assessed",
  revision: 1,
  assessed_revision: 1,
  eligible: true,
  category: "grow",
  amount_cents: 1_800_000,
  currency: "USD",
  cadence: "once",
  outcome_id: "deal-contoso",
  aggregate_cents: null,
  remaining_cents: null,
  error: null,
  assessment: {
    reason: "The expansion closes on this call.",
    goal: "Contoso's Q1 expansion",
    success_condition: "The expansion is signed.",
    sources: ["HubSpot deal Contoso expansion"],
    assumptions: [],
    uncertainty: "The close date may slip.",
    calculation: "60 seats at $300 = $18,000",
    relevance: "",
  },
};

async function openWith(financial: FinancialView | null) {
  const engine = new FakeEngine();
  engine.cards.set(PRICING_DRAFT.id, { ...PRICING_DRAFT, financial });
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  const card = await screen.findByRole("region", { name: cardOf(PRICING_DRAFT.summary) });
  return { ...page, card };
}

const detailsIn = (card: HTMLElement) => within(card).queryAllByRole("button", { name: "Details" });

it("puts the figure's Worked out and From first under Details, read only", async () => {
  const { user, card } = await openWith(GROW);
  const [details] = detailsIn(card);
  expect(details).toBeDefined();
  expect(within(card).queryByText("60 seats at $300 = $18,000")).not.toBeVisible();
  await user.click(details as HTMLElement);
  const worked = within(card).getByText("60 seats at $300 = $18,000");
  const from = within(card).getByText("HubSpot deal Contoso expansion");
  expect(worked).toBeVisible();
  expect(from).toBeVisible();
  expect(worked.previousElementSibling).toHaveTextContent("Worked out");
  expect(from.previousElementSibling).toHaveTextContent("From");
  const panel = document.getElementById(details?.getAttribute("aria-controls") ?? "");
  expect(panel?.firstElementChild?.querySelector("[data-figure-source]")).not.toBeNull();
  expect(within(card).queryByText("Wrong?")).toBeNull();
  expect(within(card).queryByRole("button", { name: "Set the right figure" })).toBeNull();
});

it("folds Details with one Escape, keeps the card open, and puts focus back on Details", async () => {
  const { user, card } = await openWith(GROW);
  const details = detailsIn(card)[0] as HTMLElement;
  details.focus();
  await user.keyboard("{Enter}");
  expect(details).toHaveAttribute("aria-expanded", "true");
  await user.keyboard("{Escape}");
  await waitFor(() => expect(details).toHaveAttribute("aria-expanded", "false"));
  expect(screen.getByRole("region", { name: cardOf(PRICING_DRAFT.summary) })).toBe(card);
  expect(document.activeElement).toBe(details);
});

it("draws no rows and no Details of its own for a figure sent with no working", async () => {
  const plain = await openWith(null);
  const before = detailsIn(plain.card).length;
  cleanup();
  const { card } = await openWith({ ...GROW, assessment: null });
  expect(within(card).queryByText("Worked out")).toBeNull();
  expect(detailsIn(card)).toHaveLength(before);
});

it("explains why no dollar figure is shown under Details on an unknown-amount Grow card", async () => {
  const unknown: FinancialView = {
    ...GROW,
    amount_cents: null,
    currency: null,
    assessment: {
      reason: "Inbound quote request could add revenue, but no budget is known yet.",
      goal: "Qualify Contoso's inquiry",
      success_condition: "Contoso signs a paid proposal.",
      sources: ["Email from Elena"],
      assumptions: [],
      uncertainty: "Seat count and pricing tier are open.",
      calculation: "No budget or seat count has been shared yet.",
      relevance: "",
    },
  };
  const { user, card } = await openWith(unknown);
  expect(card).not.toHaveTextContent("Grow");
  expect(card).not.toHaveTextContent("$");
  const [details] = detailsIn(card);
  expect(details).toBeDefined();
  await user.click(details as HTMLElement);
  const why = within(card).getByText("No budget or seat count has been shared yet.");
  expect(why).toBeVisible();
  expect(why.previousElementSibling).toHaveTextContent("Why no figure");
  expect(within(card).getByText("Contoso signs a paid proposal.")).toBeVisible();
});
