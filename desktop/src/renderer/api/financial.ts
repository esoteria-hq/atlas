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
import { useWorthApi } from "./engine-worth";
import { followed, unfollowed } from "./followed-pages";
import { useReachNow } from "../store/reach";
import type { WorthApi } from "./worth";
import { byCurrency, figureList, preciseMoney } from "../../shared/money";

export function useFinancial() {
  const api = useWorthApi();
  const engine = useEngine();
  const queries = useQueryClient();
  useEffect(() => {
    const refresh = (predicate?: (query: Query) => boolean) => {
      for (const key of ["financial", "trail", "routines", "executions", "execution"])
        void queries.invalidateQueries({ queryKey: [key], ...(predicate ? { predicate } : {}) });
    };
    const off = engine.onProfileEvent("financial.changed", () => refresh(unfollowed));
    const state = engine.onState((s) => {
      if (s === "open") refresh();
    });
    return () => {
      off();
      state();
    };
  }, [engine, queries]);
  const open = useReachNow() === "open";
  return useQuery({ ...financialQuery(api), enabled: open && !!api.financial }).data;
}

/** Home's money line and What Atlas did's doors (`financial.summary`). */
export const FINANCIAL_KEY = ["financial"] as const;

/** A work area, as `financial.summary` takes it. */
export type WorkArea = NonNullable<FinancialSummaryParams["area"]>;

/** One work area's money (`financial.summary { area }`), read again whenever Home's is. */
export function useAreaFinancial(area: WorkArea) {
  const api = useWorthApi();
  const open = useReachNow() === "open";
  useFinancial();
  return useQuery({ ...areaFinancialQuery(api, area), enabled: open && !!api.financial }).data;
}

export const areaFinancialQuery = (sources: Pick<WorthApi, "financial">, area: WorkArea) =>
  queryOptions({
    queryKey: [...FINANCIAL_KEY, area],
    queryFn: () => sources.financial?.(area) ?? null,
    ...followed("money", 30_000),
  });

export const financialQuery = (sources: Pick<WorthApi, "financial">) =>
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

/** Which money an area says: what was realized this month once anything was, else what is still
 * in play, else none. */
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

/** Realized money this month only: Home's line beneath the greeting and What Atlas did's doors
 * never display unrealized in-play amounts as generated value. */
export function realizedBasis(summary: FinancialSummary): MoneyBasis | null {
  if (someOf(summary.realized))
    return { label: "Realized this month", realized: true, figures: summary.realized };
  return null;
}

/** Home's one line of money: "Realized this month · Grow $5,000", else null when nothing has been
 * realized yet; a book with nothing is left out. */
export function moneyLine(summary: FinancialSummary): string | null {
  const basis = realizedBasis(summary);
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
