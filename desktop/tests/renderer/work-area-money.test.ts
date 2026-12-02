// An area's money (FIX-SPEC-R6 S23): the engine's outcomes placed by their card keys, counted
// once, in one area at most, per book and per currency, and never more than Home's figure.
import { describe, expect, it } from "vitest";
import type { FinancialEntry, FinancialSummary } from "../../src/contract/generated";
import { moneyBasis } from "../../src/renderer/api/financial";
import { actKey, areaMoney, needKeys } from "../../src/renderer/app/work/area-money";
import type { AreaId } from "../../src/renderer/app/work/areas";
import { placedKeys } from "../../src/renderer/app/work/use-area";
import { act, card, cardNeed, CONNECTORS, workNeed } from "./work-fixtures";

const entry = (
  id: string,
  category: "grow" | "save",
  remaining: number,
  keys: string[],
  currency = "USD",
): FinancialEntry => ({
  id,
  category,
  currency,
  amount_cents: remaining,
  aggregate_cents: remaining,
  remaining_cents: remaining,
  realized_cents: 0,
  card_keys: keys,
  explanation: {} as never,
});

const summary = (outcomes: FinancialEntry[]): FinancialSummary => {
  const sum = new Map<string, number>();
  for (const o of outcomes)
    sum.set(
      `${o.category} ${o.currency}`,
      (sum.get(`${o.category} ${o.currency}`) ?? 0) + (o.remaining_cents ?? 0),
    );
  return {
    month: "2026-11",
    realized: [],
    in_play: [...sum].map(([at, amount_cents]) => {
      const [book, currency] = at.split(" ");
      return { book: book as "grow" | "save", currency: currency as string, amount_cents };
    }),
    outcomes,
  };
};

const placed = (pairs: [string, AreaId][]) => new Map(pairs);

describe("an area's money", () => {
  it("counts an entry once however many of its cards are in the area", () => {
    const s = summary([entry("o1", "grow", 2_250_000, ["approval:a", "approval:b"])]);
    const money = areaMoney(
      "sales",
      s,
      placed([
        ["approval:a", "sales"],
        ["approval:b", "sales"],
      ]),
    );
    expect(money).toEqual({
      realized: false,
      figures: [{ book: "grow", currency: "USD", amount_cents: 2_250_000 }],
    });
  });

  it("gives an entry placed in Sales and Finance to Sales only", () => {
    const s = summary([entry("o1", "grow", 100, ["approval:a", "approval:b"])]);
    const where = placed([
      ["approval:a", "finance"],
      ["approval:b", "sales"],
    ]);
    expect(areaMoney("sales", s, where)?.figures[0]?.amount_cents).toBe(100);
    expect(areaMoney("finance", s, where)).toBeNull();
  });

  it("counts an unplaced entry nowhere", () => {
    const s = summary([entry("o1", "save", 100, ["approval:z"])]);
    for (const id of ["make", "sales", "marketing", "finance", "operations"] as const)
      expect(areaMoney(id, s, placed([]))).toBeNull();
  });

  it("never adds two currencies, and shows both", () => {
    const s = summary([
      entry("o1", "grow", 100, ["approval:a"]),
      entry("o2", "grow", 200, ["approval:b"], "EUR"),
    ]);
    const where = placed([
      ["approval:a", "sales"],
      ["approval:b", "sales"],
    ]);
    expect(areaMoney("sales", s, where)?.figures).toEqual([
      { book: "grow", currency: "USD", amount_cents: 100 },
      { book: "grow", currency: "EUR", amount_cents: 200 },
    ]);
  });

  it("reads what was realized this month once anything was", () => {
    const realized = { ...entry("o1", "save", 500, ["approval:a"]), realized_cents: 300 };
    const s: FinancialSummary = {
      month: "2026-11",
      realized: [{ book: "save", currency: "USD", amount_cents: 300 }],
      in_play: [{ book: "save", currency: "USD", amount_cents: 500 }],
      outcomes: [realized],
    };
    expect(areaMoney("finance", s, placed([["approval:a", "finance"]]))).toEqual({
      realized: true,
      figures: [{ book: "save", currency: "USD", amount_cents: 300 }],
    });
  });

  it("has nothing without a summary or a basis", () => {
    expect(areaMoney("sales", null, placed([]))).toBeNull();
    expect(areaMoney("sales", summary([]), placed([]))).toBeNull();
  });

  it("never gives the areas more than Home's figure, and never one entry twice", () => {
    const areas = ["make", "sales", "marketing", "finance", "operations"] as const;
    for (let seed = 1; seed <= 40; seed += 1) {
      const outcomes = Array.from({ length: 6 }, (_, i) =>
        entry(`o${i}`, (seed + i) % 2 ? "grow" : "save", ((seed * 7 + i * 13) % 50) * 100, [
          `approval:${(seed + i) % 5}`,
          `approval:${(seed * i) % 7}`,
        ]),
      );
      const s = summary(outcomes);
      const where = placed(
        Array.from({ length: 7 }, (_, k) => [`approval:${k}`, areas[(seed + k) % 5] as AreaId]),
      );
      const home = moneyBasis(s);
      for (const book of ["grow", "save"] as const) {
        const total = areas
          .map(
            (id) =>
              areaMoney(id, s, where)?.figures.find((f) => f.book === book)?.amount_cents ?? 0,
          )
          .reduce((a, b) => a + b, 0);
        const homeFigure = home?.figures.find((f) => f.book === book)?.amount_cents ?? 0;
        expect(total).toBeLessThanOrEqual(homeFigure);
      }
    }
  });
});

describe("the keys money is placed by", () => {
  it("keys a card by its approval and Atlas's work by its task, each card of a group its own", () => {
    const a = card("a");
    const b = card("b");
    expect(needKeys(cardNeed(a, "today", { group: [a, b] }))).toEqual(["approval:a", "approval:b"]);
    expect(needKeys(workNeed("w", "hubspot"))).toEqual(["execution:task-w"]);
  });

  it("keys a Trail record as the engine does", () => {
    expect(actKey({ id: "card:a" })).toBe("approval:a");
    expect(actKey({ id: "result:t" })).toBe("execution:t");
    expect(actKey({ id: "run:t" })).toBe("execution:t");
    expect(actKey({ id: "doc:1" })).toBeNull();
    expect(actKey({ id: "plain" })).toBeNull();
  });

  it("places the window's needs and acts by area", () => {
    const where = placedKeys({
      connectors: CONNECTORS,
      needs: [workNeed("w", "hubspot"), cardNeed(card("f", { kind: "finance.write" }))],
      acts: [act("card:h", { opens: { url: "https://x", app: "HubSpot" } }), act("card:s")],
      suggestions: [],
      skills: [],
      summary: null,
    });
    expect([...where]).toEqual([
      ["execution:task-w", "sales"],
      ["approval:f", "finance"],
      ["approval:h", "sales"],
    ]);
  });
});
