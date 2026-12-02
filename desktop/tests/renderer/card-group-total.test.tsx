// A card group shows the total money of its cards (GLOSSARY: Card group; the developer,
// 2026-11-13): its head, its row on Needs you, the page's line and the sort count the group by the
// figures its cards show, never its first card's alone. Figures in different currencies, books or
// cadences are never added: the head then shows none and each open letter its own.
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ApprovalCard, FinancialView } from "../../src/contract/generated";
import { needsOf } from "../../src/renderer/api/needs";
import { groupWorth } from "../../src/renderer/api/worth";
import { waitingPart } from "../../src/renderer/store/approvals";
import { NOW, followUp, openNeeds } from "./fake-follow-ups";

const yours = (
  card: ApprovalCard,
  cents: number,
  heading: string,
  { currency = "USD", book = "grow" }: { currency?: string; book?: "grow" | "save" } = {},
): ApprovalCard => ({
  ...card,
  heading,
  value: {
    deal_id: null,
    amount_cents: cents,
    currency,
    book,
    basis: "Pilot",
    how: "You said",
    source: null,
    by: "rep",
  },
});

const researched = (card: ApprovalCard, cents: number, cadence = "once"): ApprovalCard => ({
  ...card,
  financial: {
    eligible: true,
    category: "grow",
    amount_cents: cents,
    remaining_cents: cents,
    currency: "USD",
    cadence,
    outcome_id: `outcome-${card.id}`,
  } as FinancialView,
});

const PRIYA = yours(followUp("card-priya", "priya@acme.com", 1), 2_250_000, "Email Priya Rao");
const SAM = yours(followUp("card-sam", "sam@globex.com", 2), 1_000_000, "Email Sam Lee");
const amount = (card: ApprovalCard) => groupWorth([card]);

describe("a group's total", () => {
  it("adds the figures its cards show in one currency and book", () => {
    const total = groupWorth([PRIYA, SAM]);
    expect(total?.usd).toBe(32_500);
    expect(total?.book).toBe("grow");
    expect(total?.yours).toBe(true);
  });

  it("adds nothing for a card with no figure, and is the one figure when one card has it", () => {
    const answer = followUp("card-dana", "dana@initech.com", 3);
    expect(groupWorth([PRIYA, answer])).toEqual(amount(PRIYA));
    expect(groupWorth([answer, { ...answer, id: "card-other" }])).toBeUndefined();
  });

  it("counts a deal once, as In play does", () => {
    const deal = (card: ApprovalCard): ApprovalCard => ({
      ...card,
      value: card.value && { ...card.value, deal_id: "deal-acme", by: "atlas" },
    });
    expect(groupWorth([deal(PRIYA), deal(yours(SAM, 2_250_000, "Email Sam Lee"))])?.usd).toBe(
      22_500,
    );
  });

  it("adds a researched figure the way its card shows it", () => {
    expect(groupWorth([researched(PRIYA, 2_250_000), SAM])?.usd).toBe(32_500);
  });

  it("is none when the figures mix currencies, books or cadences", () => {
    expect(groupWorth([PRIYA, yours(SAM, 1_000_000, "x", { currency: "EUR" })])).toBeUndefined();
    expect(groupWorth([PRIYA, yours(SAM, 1_000_000, "x", { book: "save" })])).toBeUndefined();
    expect(
      groupWorth([researched(PRIYA, 2_250_000, "month"), researched(SAM, 1_000_000)]),
    ).toBeUndefined();
  });

  it("sorts a group by its total: $32,500 over a $30,000 card", () => {
    const single = yours(
      { ...followUp("card-many", "team@acme.com", 0), group: null },
      3_000_000,
      "Email the team",
    );
    const items = needsOf({
      waiting: [PRIYA, SAM, single].map((card) => waitingPart(card)),
      stuck: [],
      works: [],
      now: new Date(NOW * 1000),
    });
    expect(items.map((need) => need.key)).toEqual(["card:card-priya", "card:card-many"]);
  });
});

describe("Needs you counts a group by its total", () => {
  it("the head, the line and each letter: $32,500 on the head, each letter its own", async () => {
    const page = await openNeeds([PRIYA, SAM]);
    const group = await screen.findByRole("region", { name: "2 emails to send" });
    const header = group.querySelector("header") as HTMLElement;
    expect(header).toHaveTextContent("$32,500");
    expect(header).not.toHaveTextContent("$22,500");
    expect(screen.getByText(/rides on them/).closest("p")).toHaveTextContent(
      "$32,500 rides on them.",
    );
    for (const [name, figure] of [
      [/Email Priya Rao/, "$22,500"],
      [/Email Sam Lee/, "$10,000"],
    ] as const) {
      const line = within(group).getByRole("button", { name });
      await page.user.click(line);
      await within(line.closest("li") as HTMLElement).findByRole("region");
      expect(line).toHaveTextContent(new RegExp(`${figure.replace("$", "\\$")}.*Close$`));
      await page.user.click(line);
    }
  });

  it("the group's row ends in its total", async () => {
    const first = yours(
      { ...followUp("card-many", "team@acme.com", 0), group: null },
      4_000_000,
      "Email the team",
    );
    await openNeeds([first, PRIYA, SAM]);
    const row = await screen.findByRole("button", { name: /^2 emails to send/ });
    expect(row.querySelector("[data-row-figure]")?.textContent).toBe("$32,500");
  });

  it("figures in two currencies: the head shows no total, each letter its own", async () => {
    const page = await openNeeds([
      PRIYA,
      yours(SAM, 1_000_000, "Email Sam Lee", { currency: "EUR" }),
    ]);
    const group = await screen.findByRole("region", { name: "2 emails to send" });
    const header = group.querySelector("header") as HTMLElement;
    expect(header).not.toHaveTextContent(/[$€]/);
    expect(screen.getByText(/rides on them/).closest("p")).toHaveTextContent(
      "$22,500 and €10,000 rides on them.",
    );
    for (const [name, figure] of [
      [/Email Priya Rao/, /\$22,500.*Close$/],
      [/Email Sam Lee/, /€10,000.*Close$/],
    ] as const) {
      const line = within(group).getByRole("button", { name });
      await page.user.click(line);
      await within(line.closest("li") as HTMLElement).findByRole("region");
      expect(line).toHaveTextContent(figure);
      await page.user.click(line);
    }
  });
});
