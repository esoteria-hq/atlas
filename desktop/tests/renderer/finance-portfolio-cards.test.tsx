// Interactive FinanceSpendCard and PortfolioCard rendered under Atlas's replies.
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { FinanceSpendCard, InfoCard, PortfolioCard } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { engineDoes, openSessionPage } from "./open-session";

const SPEND_USD: FinanceSpendCard = {
  kind: "finance_spend",
  title: "Monthly Spending Breakdown",
  period: "Last 30 days",
  currency: "USD",
  total_minor: 1_550_000,
  sources: ["Mercury", "Brex"],
  categories: [
    {
      id: "saas",
      name: "Software & SaaS",
      amount_minor: 520_000,
      transaction_count: 4,
      color_index: 0,
    },
    {
      id: "cloud",
      name: "Cloud Infrastructure",
      amount_minor: 380_000,
      transaction_count: 2,
      color_index: 1,
    },
    { id: "travel", name: "Travel", amount_minor: 240_000, transaction_count: 3, color_index: 2 },
    { id: "dining", name: "Dining", amount_minor: 160_000, transaction_count: 5, color_index: 3 },
    {
      id: "marketing",
      name: "Marketing",
      amount_minor: 140_000,
      transaction_count: 2,
      color_index: 4,
    },
    {
      id: "office",
      name: "Office Supplies",
      amount_minor: 110_000,
      transaction_count: 2,
      color_index: 5,
    },
  ],
  transactions: [
    {
      merchant: "AWS",
      category_id: "cloud",
      amount_minor: 280_000,
      currency: "USD",
      date: "Dec 14",
      account: "Mercury Checking",
    },
    {
      merchant: "Vercel",
      category_id: "cloud",
      amount_minor: 100_000,
      currency: "USD",
      date: "Dec 12",
      account: "Brex Card",
    },
    {
      merchant: "Figma",
      category_id: "saas",
      amount_minor: 180_000,
      currency: "USD",
      date: "Dec 11",
      account: "Brex Card",
    },
    {
      merchant: "Linear",
      category_id: "saas",
      amount_minor: 140_000,
      currency: "USD",
      date: "Dec 10",
      account: "Brex Card",
    },
    {
      merchant: "Notion",
      category_id: "saas",
      amount_minor: 120_000,
      currency: "USD",
      date: "Dec 9",
      account: "Brex Card",
    },
    {
      merchant: "Slack",
      category_id: "saas",
      amount_minor: 80_000,
      currency: "USD",
      date: "Dec 8",
      account: "Brex Card",
    },
    {
      merchant: "Delta Air Lines",
      category_id: "travel",
      amount_minor: 190_000,
      currency: "USD",
      date: "Dec 7",
      account: "Brex Card",
    },
    {
      merchant: "Nopa",
      category_id: "dining",
      amount_minor: 95_000,
      currency: "USD",
      date: "Dec 6",
      account: "Brex Card",
    },
    {
      merchant: "Google Ads",
      category_id: "marketing",
      amount_minor: 140_000,
      currency: "USD",
      date: "Dec 5",
      account: "Mercury Checking",
    },
    {
      merchant: "Staples",
      category_id: "office",
      amount_minor: 110_000,
      currency: "USD",
      date: "Dec 4",
      account: "Brex Card",
    },
  ],
  default_selected_categories: ["saas", "cloud", "travel", "dining", "marketing"],
  url: "https://app.mercury.com/transactions",
};

const SPEND_JPY: FinanceSpendCard = {
  kind: "finance_spend",
  title: "Tokyo Trip Spend",
  period: "Dec 2026",
  currency: "JPY",
  total_minor: 185_000,
  sources: ["Plaid"],
  categories: [
    { id: "hotel", name: "Lodging", amount_minor: 120_000, transaction_count: 1, color_index: 0 },
    { id: "food", name: "Dining", amount_minor: 65_000, transaction_count: 2, color_index: 1 },
  ],
  transactions: [
    {
      merchant: "Park Hyatt Tokyo",
      category_id: "hotel",
      amount_minor: 120_000,
      currency: "JPY",
      date: "Dec 10",
      account: "Sapphire Reserve",
    },
    {
      merchant: "Sushi Saito",
      category_id: "food",
      amount_minor: 45_000,
      currency: "JPY",
      date: "Dec 11",
      account: "Sapphire Reserve",
    },
    {
      merchant: "Blue Bottle Shibuya",
      category_id: "food",
      amount_minor: 1_250,
      currency: "USD",
      date: "Dec 12",
      account: "Sapphire Reserve",
    },
  ],
  default_selected_categories: ["hotel", "food"],
  url: null,
};

const PORTFOLIO: PortfolioCard = {
  kind: "portfolio",
  title: "Portfolio Snapshot",
  as_of: "Updated today",
  currency: "USD",
  total_minor: 25_000_000,
  change_label: "+4.8% 30d",
  sources: ["Mercury", "Robinhood", "Coinbase"],
  holdings: [
    {
      name: "Vanguard S&P 500 ETF",
      symbol: "VOO",
      source: "Robinhood",
      asset_class: "etf",
      value_minor: 14_250_000,
      allocation_pct: 57,
      change_pct: 3.9,
    },
    {
      name: "Operating Cash",
      symbol: null,
      source: "Mercury",
      asset_class: "cash",
      value_minor: 7_500_000,
      allocation_pct: 30,
      change_pct: null,
    },
    {
      name: "Bitcoin",
      symbol: "BTC",
      source: "Coinbase",
      asset_class: "crypto",
      value_minor: 3_250_000,
      allocation_pct: 13,
      change_pct: -2.1,
    },
  ],
  url: "https://app.mercury.com/accounts",
};

async function openWithCards(cards: InfoCard[], prompt = "Show finances") {
  const engine = new FakeEngine();
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), `${prompt}{Enter}`);
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.showInfoCards("show", cards, { quiet: true });
    run.complete("Here is the financial summary.");
  });
  return { engine, ...opened };
}

const cardRegion = (name: string) => screen.getByRole("region", { name });

describe("finance and portfolio info cards", () => {
  it("renders FinanceSpendCard, enforces the 5-category filter cap, updates totals/transactions, and dispatches chat action", async () => {
    const { engine, user } = await openWithCards([SPEND_USD], "Break down last 30 days spend");

    const card = cardRegion("Monthly Spending Breakdown");
    expect(card).toHaveTextContent("Last 30 days");
    expect(card).toHaveTextContent("Mercury, Brex");
    expect(card).toHaveTextContent("5 of 5 filters active");
    expect(card).toHaveTextContent("$14,400.00");

    const filterGroup = within(card).getByRole("group", { name: "Spending categories" });
    const saasBtn = within(filterGroup).getByRole("button", { name: /Software & SaaS/ });
    const officeBtn = within(filterGroup).getByRole("button", { name: /Office Supplies/ });
    expect(saasBtn).toHaveAttribute("aria-pressed", "true");
    expect(officeBtn).toHaveAttribute("aria-pressed", "false");

    await user.click(officeBtn);
    expect(officeBtn).toHaveAttribute("aria-pressed", "false");
    expect(within(card).getByRole("status")).toHaveTextContent(
      "Up to 5 categories can be compared at once.",
    );

    const breakdown = within(card).getByRole("list", { name: "Category breakdown" });
    expect(within(breakdown).getAllByRole("listitem")).toHaveLength(5);

    expect(
      within(card).getByRole("button", { name: "Show all 9 transactions" }),
    ).toBeInTheDocument();
    await user.click(within(card).getByRole("button", { name: "Show all 9 transactions" }));
    expect(within(card).getByRole("button", { name: "Show fewer" })).toBeInTheDocument();
    expect(card).toHaveTextContent("Google Ads");

    await user.click(saasBtn);
    expect(saasBtn).toHaveAttribute("aria-pressed", "false");
    expect(card).toHaveTextContent("4 of 5 filters active");
    expect(card).toHaveTextContent("$9,200.00");
    expect(within(card).queryByRole("status")).not.toBeInTheDocument();
    expect(card).not.toHaveTextContent("Figma");

    await user.click(officeBtn);
    expect(officeBtn).toHaveAttribute("aria-pressed", "true");
    expect(card).toHaveTextContent("5 of 5 filters active");
    expect(card).toHaveTextContent("$10,300.00");
    expect(card).toHaveTextContent("Staples");

    await user.click(within(card).getByRole("button", { name: "Reset filters" }));
    expect(saasBtn).toHaveAttribute("aria-pressed", "true");
    expect(officeBtn).toHaveAttribute("aria-pressed", "false");
    expect(card).toHaveTextContent("$14,400.00");

    expect(within(card).getByRole("link", { name: "Open" })).toHaveAttribute(
      "href",
      "https://app.mercury.com/transactions",
    );

    await user.click(within(card).getByRole("button", { name: "Ask about this spend" }));
    const followUp = await engine.nextRun();
    expect(followUp.prompt).toContain("Monthly Spending Breakdown");
    expect(followUp.prompt).toContain("Software & SaaS");
    await engineDoes(() => followUp.complete("Reviewing your spending categories."));
  });

  it("defaults to 5 categories when default_selected_categories is empty and keeps at least 1 category active", async () => {
    const { user } = await openWithCards(
      [{ ...SPEND_USD, title: "Default Cap Spend", default_selected_categories: [] }],
      "Show default spend",
    );

    const card = cardRegion("Default Cap Spend");
    expect(card).toHaveTextContent("5 of 5 filters active");

    const filterGroup = within(card).getByRole("group", { name: "Spending categories" });
    await user.click(within(filterGroup).getByRole("button", { name: /Cloud Infrastructure/ }));
    await user.click(within(filterGroup).getByRole("button", { name: /Travel/ }));
    await user.click(within(filterGroup).getByRole("button", { name: /Dining/ }));
    await user.click(within(filterGroup).getByRole("button", { name: /Marketing/ }));
    expect(card).toHaveTextContent("1 of 5 filters active");

    const lastBtn = within(filterGroup).getByRole("button", { name: /Software & SaaS/ });
    expect(lastBtn).toHaveAttribute("aria-pressed", "true");
    await user.click(lastBtn);
    expect(lastBtn).toHaveAttribute("aria-pressed", "true");
    expect(card).toHaveTextContent("1 of 5 filters active");
  });

  it("formats zero-decimal JPY and mixed-currency transactions accurately without float rounding", async () => {
    await openWithCards([SPEND_JPY], "Show my Tokyo trip spend");

    const card = cardRegion("Tokyo Trip Spend");
    expect(card).toHaveTextContent("¥185,000");
    expect(card).toHaveTextContent("¥120,000");
    expect(card).toHaveTextContent("¥45,000");
    expect(card).toHaveTextContent("$12.50");
    expect(card).not.toHaveTextContent("¥1,850.00");
    expect(within(card).queryByRole("link", { name: "Open" })).not.toBeInTheDocument();
  });

  it("renders PortfolioCard, filters holdings by asset class, shows allocation bar, and triggers portfolio analysis", async () => {
    const { engine, user } = await openWithCards([PORTFOLIO], "How is my portfolio allocated?");

    const card = cardRegion("Portfolio Snapshot");
    expect(card).toHaveTextContent("Updated today");
    expect(card).toHaveTextContent("Mercury, Robinhood, Coinbase");
    expect(card).toHaveTextContent("$250,000.00");
    expect(card).toHaveTextContent("+4.8% 30d");

    expect(within(card).getByLabelText("Portfolio allocation")).toBeInTheDocument();

    const holdingsList = within(card).getByRole("list", { name: "Portfolio holdings" });
    expect(within(holdingsList).getAllByRole("listitem")).toHaveLength(3);
    expect(card).toHaveTextContent("Vanguard S&P 500 ETF");
    expect(card).toHaveTextContent("VOO");
    expect(card).toHaveTextContent("57%");
    expect(card).toHaveTextContent("+3.9%");
    expect(card).toHaveTextContent("-2.1%");

    const classFilters = within(card).getByRole("group", { name: "Asset classes" });
    const allBtn = within(classFilters).getByRole("button", { name: "All" });
    const cashBtn = within(classFilters).getByRole("button", { name: "Cash" });
    const cryptoBtn = within(classFilters).getByRole("button", { name: "Crypto" });
    expect(allBtn).toHaveAttribute("aria-pressed", "true");

    await user.click(cashBtn);
    expect(cashBtn).toHaveAttribute("aria-pressed", "true");
    expect(within(holdingsList).getAllByRole("listitem")).toHaveLength(1);
    expect(within(holdingsList).getByText("Operating Cash")).toBeInTheDocument();
    expect(within(holdingsList).queryByText("Bitcoin")).not.toBeInTheDocument();
    expect(card).toHaveTextContent("$75,000.00");

    await user.click(cryptoBtn);
    expect(cryptoBtn).toHaveAttribute("aria-pressed", "true");
    expect(within(holdingsList).getAllByRole("listitem")).toHaveLength(1);
    expect(within(holdingsList).getByText("Bitcoin")).toBeInTheDocument();
    expect(card).toHaveTextContent("$32,500.00");

    await user.click(allBtn);
    expect(within(holdingsList).getAllByRole("listitem")).toHaveLength(3);

    expect(within(card).getByRole("link", { name: "Open" })).toHaveAttribute(
      "href",
      "https://app.mercury.com/accounts",
    );

    await user.click(within(card).getByRole("button", { name: "Analyze portfolio" }));
    const analyzeRun = await engine.nextRun();
    expect(analyzeRun.prompt).toContain("Portfolio Snapshot");
    expect(analyzeRun.prompt).toContain("$250,000.00");
    await engineDoes(() => analyzeRun.complete("Analyzing portfolio allocation."));
  });
});
