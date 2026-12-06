// Canonical financial totals refresh on focus, reconnect and while Home remains open.
import { useEffect } from "react";
import { useEngine } from "./engine-context";
import { type Query, queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import type {
  FinancialFigure,
  FinancialSummary,
  FinancialSummaryParams,
  FinancialView,
} from "../../contract/generated";
import { followed, unfollowed } from "./followed-pages";
import { type AtlasSources, useSources } from "./sources";
import { byCurrency, figureList, preciseMoney } from "../../shared/money";

export function useFinancial() {
  const sources = useSources();
  const engine = useEngine();
  const queries = useQueryClient();
  useEffect(() => {
    const refresh = (predicate?: (query: Query) => boolean) => {
      for (const key of ["financial", "trail", "routines", "executions", "execution"])
        void queries.invalidateQueries({ queryKey: [key], predicate });
    };
    // A burst of researched cards says it about once a second, and a page the engine follows it
    // names itself when its money changes: only the rest are read again.
    const off = engine.onProfileEvent("financial.changed", () => refresh(unfollowed));
    const state = engine.onState((s) => {
      if (s === "open") refresh();
    });
    return () => {
      off();
      state();
    };
  }, [engine, queries]);
  return useQuery({ ...financialQuery(sources), enabled: !!sources.financial }).data;
}

/** Home's money line and What Atlas did's doors (`financial.summary`). */
export const FINANCIAL_KEY = ["financial"] as const;

/** A work area, as `financial.summary` takes it. */
export type WorkArea = NonNullable<FinancialSummaryParams["area"]>;

/** One work area's money (`financial.summary { area }`), read again whenever Home's is. */
export function useAreaFinancial(area: WorkArea) {
  const sources = useSources();
  useFinancial();
  return useQuery({ ...areaFinancialQuery(sources, area), enabled: !!sources.financial }).data;
}

export const areaFinancialQuery = (sources: Pick<AtlasSources, "financial">, area: WorkArea) =>
  queryOptions({
    queryKey: [...FINANCIAL_KEY, area],
    queryFn: () => sources.financial?.(area) ?? null,
    ...followed("money", 30_000),
  });

export const financialQuery = (sources: Pick<AtlasSources, "financial">) =>
  queryOptions({
    queryKey: FINANCIAL_KEY,
    queryFn: () => sources.financial?.() ?? null,
    ...followed("money", 30_000),
  });

export function financialWords(figures: readonly FinancialFigure[], book: "grow" | "save") {
  const values = figures.filter((f) => f.book === book);
  if (!values.length) return "$0";
  return figureList(
    byCurrency(values, (f) => f.currency).map((f) => preciseMoney(f.amount_cents, f.currency)),
  );
}

export function financialTally(figures: readonly FinancialFigure[], answers: number) {
  if (!answers && !figures.some((f) => f.amount_cents !== 0)) return null;
  return {
    grow: (figures.find((f) => f.book === "grow" && f.currency === "USD")?.amount_cents ?? 0) / 100,
    save: (figures.find((f) => f.book === "save" && f.currency === "USD")?.amount_cents ?? 0) / 100,
    answers,
    other: figures
      .filter((f) => f.currency !== "USD")
      .map((f) => ({ book: f.book, amount: f.amount_cents / 100, currency: f.currency })),
  };
}

/** Which money Home's line and What Atlas did's doors say (the rep, 2026-10-18): what was realized
 * this month once anything was, else what is still in play (all of it, from any month), else
 * none. */
export interface MoneyBasis {
  label: "Realized this month" | "In play";
  realized: boolean;
  figures: readonly FinancialFigure[];
}

export function moneyBasis(summary: FinancialSummary): MoneyBasis | null {
  if (someOf(summary.realized))
    return { label: "Realized this month", realized: true, figures: summary.realized };
  if (someOf(summary.in_play))
    return { label: "In play", realized: false, figures: summary.in_play };
  return null;
}

/** Home's one line of money: "Realized this month · Grow $5,000", else "In play · Grow $84,000 ·
 * Save $22,500", else null; a book with nothing is left out. */
export function moneyLine(summary: FinancialSummary): string | null {
  const basis = moneyBasis(summary);
  if (!basis) return null;
  const books = (["grow", "save"] as const)
    .filter((book) => basis.figures.some((f) => f.book === book && f.amount_cents !== 0))
    .map((book) => `${book === "grow" ? "Grow" : "Save"} ${financialWords(basis.figures, book)}`);
  return [basis.label, ...books].join(" · ");
}

/** The benefits that make up a door's figure, each as a card's researched figure would read:
 * realized this month, or still in play, in `book`. Their amounts add up to the door's. */
export function benefitsBehind(
  summary: FinancialSummary,
  basis: MoneyBasis,
  book: "grow" | "save",
): FinancialView[] {
  return (summary.outcomes ?? [])
    .filter((entry) => entry.category === book)
    .map((entry) => ({
      entry,
      amount: basis.realized ? entry.realized_cents : (entry.remaining_cents ?? 0),
    }))
    .filter(({ amount }) => amount !== 0)
    .map(({ entry, amount }) => ({
      status: "assessed",
      revision: 0,
      assessed_revision: null,
      eligible: true,
      category: book,
      amount_cents: amount,
      currency: entry.currency,
      cadence: null,
      outcome_id: entry.id,
      assessment: entry.explanation,
      error: null,
      history: entry.history ?? [],
    }));
}

const someOf = (figures: readonly FinancialFigure[]) => figures.some((f) => f.amount_cents !== 0);
