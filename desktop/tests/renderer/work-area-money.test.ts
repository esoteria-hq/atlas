// An area's money (FIX-SPEC-R6 S23): the engine counts the area's own (`financial.summary
// { area }`), and the area says it on Home's basis, per book and per currency.
import { describe, expect, it } from "vitest";
import type { FinancialSummary } from "../../src/contract/generated";
import { areaMoney } from "../../src/renderer/app/work/area-money";

const summary = (
  in_play: FinancialSummary["in_play"],
  realized: FinancialSummary["realized"] = [],
): FinancialSummary => ({ month: "2026-11", in_play, realized, outcomes: [] });

describe("an area's money", () => {
  it("is what its own summary has in play, each currency on its own", () => {
    const money = areaMoney(
      summary([
        { book: "grow", currency: "USD", amount_cents: 100 },
        { book: "grow", currency: "EUR", amount_cents: 200 },
      ]),
    );
    expect(money).toEqual({
      realized: false,
      figures: [
        { book: "grow", currency: "USD", amount_cents: 100 },
        { book: "grow", currency: "EUR", amount_cents: 200 },
      ],
    });
  });

  it("reads what was realized this month once anything was", () => {
    const money = areaMoney(
      summary(
        [{ book: "save", currency: "USD", amount_cents: 500 }],
        [{ book: "save", currency: "USD", amount_cents: 300 }],
      ),
    );
    expect(money).toEqual({
      realized: true,
      figures: [{ book: "save", currency: "USD", amount_cents: 300 }],
    });
  });

  it("has nothing without a summary or a basis", () => {
    expect(areaMoney(null)).toBeNull();
    expect(areaMoney(summary([]))).toBeNull();
  });
});
