// Every card's pill says the one thing the user needs now, decided in one place (`pillSays`).
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { FinancialView, ProductivityCategory } from "../../src/contract/generated";
import { CategoryTag, pillWorth } from "../../src/renderer/app/approvals/CategoryTag";
import { type CardStateTone, CardStatePill } from "../../src/renderer/components/card-frame";

const researched = (category: "grow" | "save"): FinancialView => ({
  status: "assessed",
  revision: 1,
  assessed_revision: 1,
  eligible: true,
  category,
  amount_cents: 1_400_000,
  currency: "USD",
  cadence: null,
  outcome_id: "benefit-acme",
  assessment: null,
  error: null,
});

const MONEY: Record<ProductivityCategory, { financial: FinancialView | null; said: string }> = {
  grow: { financial: researched("grow"), said: "$14,000 Grow" },
  save: { financial: researched("save"), said: "$14,000 Save" },
  answer: { financial: null, said: "Answer" },
};

const STATES: Record<CardStateTone, { word: string; money: boolean }> = {
  working: { word: "Sending…", money: false },
  success: { word: "Sent", money: true },
  failure: { word: "Didn't send", money: false },
  stopped: { word: "Paused", money: false },
  quiet: { word: "Dismissed", money: false },
  handed: { word: "Handed back", money: false },
};

describe("a card's pill", () => {
  for (const [tone, { word, money: saysMoney }] of Object.entries(STATES)) {
    for (const [category, { financial, said }] of Object.entries(MONEY)) {
      it(`${tone} with ${category} money says ${saysMoney ? `${word} · ${said}` : word}`, () => {
        const { container } = render(
          <CardStatePill
            state={{ tone: tone as CardStateTone, word }}
            worth={pillWorth({ financial, category: category as ProductivityCategory })}
          />,
        );

        expect(container.textContent).toBe(saysMoney ? `${word} · ${said}` : word);
      });
    }
  }

  for (const [category, { financial, said }] of Object.entries(MONEY)) {
    it(`waiting with ${category} money shows ${said}`, () => {
      render(
        <span data-testid="tag">
          <CategoryTag financial={financial} category={category as ProductivityCategory} />
        </span>,
      );

      expect(screen.getByTestId("tag").textContent).toContain(said);
    });
  }
});
