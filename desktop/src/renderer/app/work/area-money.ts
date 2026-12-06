// An area's money (FIX-SPEC-R6 S23): the engine counts it (`financial.summary { area }`, only the
// benefits of that area's work), and the area says it on Home's basis: what was realized this
// month once anything was, else what is in play (`moneyBasis`). Per book and per currency, never
// added across currencies.
import type { FinancialFigure, FinancialSummary } from "../../../contract/generated";
import { moneyBasis } from "../../api/financial";

/** One figure an area holds: a book's amount in one currency. */
export type AreaFigure = FinancialFigure;

/** What an area says of its money: the basis Home uses and the area's figures on it. */
export interface AreaMoney {
  realized: boolean;
  figures: AreaFigure[];
}

/** The area's figures on Home's basis, from its own summary; null when it has none. */
export function areaMoney(summary: FinancialSummary | null | undefined): AreaMoney | null {
  const basis = summary ? moneyBasis(summary) : null;
  const figures = basis?.figures.filter((f) => f.amount_cents !== 0) ?? [];
  return basis && figures.length ? { realized: basis.realized, figures: [...figures] } : null;
}
