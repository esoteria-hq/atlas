// An area's money, from the engine's outcomes only: under the truth at worst, never over it.
import type { FinancialFigure, FinancialSummary } from "../../../contract/generated";
import { moneyBasis } from "../../api/financial";
import type { Need } from "../../api/needs";
import type { TrailRecord } from "../../api/trail";
import { AREAS, type AreaId } from "./areas";

/** A waiting card's money keys, as the engine keys them (`financial_cards.card_key`). */
export function needKeys(need: Need): string[] {
  if (need.from === "work") return [`execution:${need.work.task.id}`];
  const parts = need.group ?? [need.part];
  return parts.map((part) => `approval:${part.card.id}`);
}

/** A Trail record's money key, as trail_handlers.py's `_financial_key` reads it; else null. */
export function actKey(record: Pick<TrailRecord, "id">): string | null {
  const at = record.id.indexOf(":");
  if (at < 0) return null;
  const prefix = record.id.slice(0, at);
  const id = record.id.slice(at + 1);
  if (prefix === "card") return `approval:${id}`;
  if (prefix === "result" || prefix === "run" || prefix === "answer") return `execution:${id}`;
  return null;
}

export type AreaFigure = FinancialFigure;

export interface AreaMoney {
  realized: boolean;
  figures: AreaFigure[];
}

const ORDER: readonly AreaId[] = AREAS.map((area) => area.id);

function entryArea(keys: readonly string[], placed: ReadonlyMap<string, AreaId>): AreaId | null {
  let best: AreaId | null = null;
  for (const key of keys) {
    const area = placed.get(key);
    if (area && (best === null || ORDER.indexOf(area) < ORDER.indexOf(best))) best = area;
  }
  return best;
}

/** Per book and currency, on Home's basis; null with no basis or nothing placed in the area. */
export function areaMoney(
  area: AreaId,
  summary: FinancialSummary | null | undefined,
  placed: ReadonlyMap<string, AreaId>,
): AreaMoney | null {
  if (!summary) return null;
  const basis = moneyBasis(summary);
  if (!basis) return null;
  const sums = new Map<string, AreaFigure>();
  for (const entry of summary.outcomes ?? []) {
    if (entry.category === "answer" || !entry.currency) continue;
    if (entryArea(entry.card_keys, placed) !== area) continue;
    const amount = basis.realized ? entry.realized_cents : (entry.remaining_cents ?? 0);
    if (amount === 0) continue;
    const at = `${entry.category} ${entry.currency}`;
    const sum = sums.get(at);
    if (sum) sum.amount_cents += amount;
    else sums.set(at, { book: entry.category, currency: entry.currency, amount_cents: amount });
  }
  const figures = [...sums.values()].filter((f) => f.amount_cents !== 0);
  return figures.length ? { realized: basis.realized, figures } : null;
}
