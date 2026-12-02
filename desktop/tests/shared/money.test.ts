// Money prints to the cent and is never rounded: whole amounts bare, anything else with two decimals.
import { describe, expect, it } from "vitest";
import { inPlayWords, type Worth } from "../../src/renderer/api/worth";
import { financialWords } from "../../src/renderer/api/financial";
import { byCurrency, figureList, money, preciseMoney } from "../../src/shared/money";

describe("preciseMoney", () => {
  it("prints cents with both digits", () => {
    expect(preciseMoney(117250, "USD")).toBe("$1,172.50");
    expect(preciseMoney(18450, "USD")).toBe("$184.50");
    expect(preciseMoney(105, "USD")).toBe("$1.05");
  });

  it("prints whole amounts with no decimals", () => {
    expect(preciseMoney(2250000, "USD")).toBe("$22,500");
    expect(preciseMoney(1200000, "EUR")).toBe("€12,000");
  });

  it("keeps the minus on a correction", () => {
    expect(preciseMoney(-18450, "USD")).toBe("−$184.50");
  });
});

// R33: a figure is formatted by its own currency, never a sign written in by hand, and figures in
// different currencies are never added.
describe("each figure in its own currency", () => {
  it("USD, EUR and INR take their own sign; a currency with none keeps its code after", () => {
    expect(preciseMoney(50, "USD")).toBe("$0.50");
    expect(preciseMoney(123456789, "USD")).toBe("$1,234,567.89");
    expect(preciseMoney(1200050, "EUR")).toBe("€12,000.50");
    expect(preciseMoney(12345600, "INR")).toBe("₹123,456");
    expect(money({ amount: 9500, currency: "XDR" })).toBe("9,500 XDR");
    expect(preciseMoney(950050, "XDR")).toBe("9,500.50 XDR");
    expect(preciseMoney(-950050, "XDR")).toBe("−9,500.50 XDR");
  });

  it("keeps CHF amounts exact across runtime currency-data versions", () => {
    // CLDR 49 added the CHF narrow symbol Fr.; older runtimes retain its code.
    expect(["9,500 CHF", "Fr.9,500"]).toContain(money({ amount: 9500, currency: "CHF" }));
    expect(["9,500.50 CHF", "Fr.9,500.50"]).toContain(preciseMoney(950050, "CHF"));
  });

  it("a total that would mix currencies says each side by side", () => {
    const worth = (amount: number, currency: string): Worth => ({
      book: "grow",
      usd: currency === "USD" ? amount : 0,
      ...(currency === "USD" ? {} : { other: { amount, currency } }),
    });
    expect(inPlayWords([worth(0.5, "USD"), worth(1000, "EUR"), worth(250000, "INR")])).toBe(
      "$0.50, €1,000, and ₹250,000",
    );
    expect(inPlayWords([worth(1000, "EUR"), worth(500, "EUR")])).toBe("€1,500");
  });
});

// R90: two or more currencies read as a list, in one order on every page: the profile's own
// currency first, then the others by code.
describe("figures in several currencies", () => {
  it("one, two and three currencies", () => {
    expect(figureList(["$5"])).toBe("$5");
    expect(figureList(["$5", "€3"])).toBe("$5 and €3");
    expect(figureList(["$5", "€3", "₹2"])).toBe("$5, €3, and ₹2");
  });

  it("the profile's own currency leads, then the others by code", () => {
    expect(byCurrency(["INR", "EUR", "USD", "CHF"], (c) => c)).toEqual([
      "USD",
      "CHF",
      "EUR",
      "INR",
    ]);
  });

  it("Home's and What Atlas did's money line reads the stress profile's Grow as one list", () => {
    const fig = (amount_cents: number, currency: string) =>
      ({ book: "grow", amount_cents, currency }) as Parameters<typeof financialWords>[0][number];
    expect(
      financialWords([fig(1200000, "EUR"), fig(25000000, "INR"), fig(132306789, "USD")], "grow"),
    ).toBe("$1,323,067.89, €12,000, and ₹250,000");
    expect(financialWords([fig(1200000, "EUR"), fig(132306789, "USD")], "grow")).toBe(
      "$1,323,067.89 and €12,000",
    );
    expect(financialWords([fig(132306789, "USD")], "grow")).toBe("$1,323,067.89");
  });
});
