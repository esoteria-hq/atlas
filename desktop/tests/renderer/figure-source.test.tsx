// R131 (RULINGS-R5-VERDICT, checkpoint 13; D-b3): a priced card says where its figure comes from
// under its own Details, first and read only: the figure's Worked out and From rows, with no
// Wrong? and no field. A card that had nothing under Details now has Details; a figure the engine
// sent with no working draws nothing and no empty Details. Details is one open thing: one Escape
// folds it, the card stays open, and focus is back on Details (Rules B and C.5).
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
  // First under Details: nothing folded comes before the figure's rows.
  const panel = document.getElementById(details?.getAttribute("aria-controls") ?? "");
  expect(panel?.firstElementChild?.querySelector("[data-figure-source]")).not.toBeNull();
  // Read only: no Wrong?, no field, no key to set a figure.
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
