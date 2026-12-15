// Needs you background finance.buy and cancellation cards with amber Save tag and .btn-save key.
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ApprovalCard, Worth } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { cardOf, openMainWindow, railTo } from "./open-main-window";

const NOW = Date.UTC(2026, 11, 15, 10, 0) / 1000;

const SAVE_WORTH: Worth = {
  deal_id: null,
  amount_cents: 14_400,
  currency: "USD",
  book: "save",
  basis: "Breville Bambino Plus below $380.00 ceiling",
  how: "$499.00 list vs $355.00 live price",
  source: "Breville",
  by: "atlas",
};

const BUY_SAVE_WITH_VALUE: ApprovalCard = {
  id: "card-buy-save-1",
  session_id: "session-buy",
  kind: "finance.buy",
  account: "Sam Rivera",
  summary: "Buy Breville Bambino Plus from Breville for $355.00",
  status: "pending",
  lifecycle: { status: "pending" },
  edited: false,
  body: {
    kind: "finance.buy",
    purchase: {
      provider: "vault_card",
      app: "Vault Card",
      item: "Breville Bambino Plus",
      merchant: "Breville",
      site: "https://www.breville.com",
      amount: { amount_minor: 35_500, currency: "USD", display: "$355.00" },
      lines: [{ label: "1 x Breville Bambino Plus", value: "$355.00" }],
      card: "Visa ending 4242",
      pay_with: ["Visa ending 4242"],
      status: null,
      test: false,
      outcome: null,
      confirmation: null,
      savings_display: "Save $144.00",
    },
  },
  value: SAVE_WORTH,
  proposed_at: NOW,
  click_only: true,
  yes_word: "Buy",
  yes_key: "Buy $355.00",
  no_word: "Deny",
  place: "approvals",
  category: "save",
};

const BUY_SAVE_CARD_ONLY: ApprovalCard = {
  ...BUY_SAVE_WITH_VALUE,
  id: "card-buy-save-2",
  value: null,
  financial: null,
};

const CANCEL_SAVE_CARD: ApprovalCard = {
  id: "card-cancel-save-1",
  session_id: "session-sub",
  kind: "browser.send",
  account: "Northwind Creative Cloud",
  summary: "Cancel Northwind Pro annual plan before renewal",
  heading: "Cancel Northwind Pro subscription?",
  status: "pending",
  lifecycle: { status: "pending" },
  edited: false,
  body: {
    kind: "browser.send",
    browser: {
      url: "https://account.northwind.example/billing",
      site: "Northwind Billing",
      title: "Cancel subscription",
      button: "Confirm cancellation",
      fields: [{ label: "Plan", value: "Northwind Pro Annual", one_line: true }],
    },
  },
  value: {
    deal_id: null,
    amount_cents: 30_000,
    currency: "USD",
    book: "save",
    basis: "Unused Northwind Pro seat",
    how: "$25/mo x 12 months",
    source: "Northwind Billing",
    by: "atlas",
  },
  proposed_at: NOW - 60,
  click_only: true,
  yes_word: "Cancel plan",
  no_word: "Keep",
  place: "approvals",
  category: "save",
};

describe("Needs you Save commerce approval cards", () => {
  it("renders background finance.buy Save card with amber Save tag and .btn-save approval key", async () => {
    const engine = new FakeEngine();
    engine.cards.set(BUY_SAVE_WITH_VALUE.id, structuredClone(BUY_SAVE_WITH_VALUE));

    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);

    const card = await screen.findByRole("region", { name: cardOf(BUY_SAVE_WITH_VALUE.summary) });
    expect(card).toHaveTextContent("$144 Save");
    expect(card.querySelector(".bg-save-soft .bg-save")).toBeInTheDocument();

    const buyKey = within(card).getByRole("button", { name: "Buy $355.00" });
    expect(buyKey).toHaveAttribute("data-variant", "save");
    expect(buyKey).toHaveClass("btn-yes", "btn-save");
  });

  it("renders finance.buy Save card with .btn-save key even when worth figure is absent", async () => {
    const engine = new FakeEngine();
    engine.cards.set(BUY_SAVE_CARD_ONLY.id, structuredClone(BUY_SAVE_CARD_ONLY));

    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);

    const card = await screen.findByRole("region", { name: cardOf(BUY_SAVE_CARD_ONLY.summary) });
    const buyKey = within(card).getByRole("button", { name: "Buy $355.00" });
    expect(buyKey).toHaveAttribute("data-variant", "save");
    expect(buyKey).toHaveClass("btn-yes", "btn-save");
  });

  it("renders subscription cancellation Save card with amber Save tag and .btn-save key", async () => {
    const engine = new FakeEngine();
    engine.cards.set(CANCEL_SAVE_CARD.id, structuredClone(CANCEL_SAVE_CARD));

    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);

    const card = await screen.findByRole("region", { name: cardOf(CANCEL_SAVE_CARD.summary) });
    expect(card).toHaveTextContent("$300 Save");
    expect(card.querySelector(".bg-save-soft .bg-save")).toBeInTheDocument();

    const cancelKey = within(card).getByRole("button", { name: "Cancel plan" });
    expect(cancelKey).toHaveAttribute("data-variant", "save");
    expect(cancelKey).toHaveClass("btn-yes", "btn-save");
  });
});
