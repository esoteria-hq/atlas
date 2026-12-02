// An area's money, from the engine's outcomes only (FIX-SPEC-R6 S23). Home's line says what was
// realized this month once anything was, else what is in play (`moneyBasis`); its outcomes are
// `financial.summary`'s per-book entries, whose amounts add up to the book's figure. An entry
// belongs to an area when one of its `card_keys` is the key of a card or a Trail record that S4
// places there; placed in two areas, it goes to the first in `AREAS`' order; placed in none, it is
// left out of every area. Amounts are added per book and per currency, never across currencies,
// never from rows' own figures, never estimated. So an area's figure can be under the truth and is
// never over it. With engine ask 9 (`financial.summary { area }`) the engine's own figure replaces
// this.
import type { FinancialFigure, FinancialSummary } from "../../../contract/generated";
import { moneyBasis } from "../../api/financial";
import type { Need } from "../../api/needs";
import type { TrailRecord } from "../../api/trail";
import { AREAS, type AreaId } from "./areas";

/** The financial key of a card waiting on the user, as the engine keys its money research
 * (`financial_cards.card_key`): an approval card by its id, Atlas's own work by its task. A card
 * group's cards are each their own. */
export function needKeys(need: Need): string[] {
  if (need.from === "work") return [`execution:${need.work.task.id}`];
  const parts = need.group ?? [need.part];
  return parts.map((part) => `approval:${part.card.id}`);
}

/** The financial key of a Trail record, as the engine reads it for the record's own figure
 * (`atlas/api/trail_handlers.py` `_financial_key`): a card's record is its approval, a result, run
 * or answer is its task's work; anything else has none. */
export function actKey(record: Pick<TrailRecord, "id">): string | null {
  const at = record.id.indexOf(":");
  if (at < 0) return null;
  const prefix = record.id.slice(0, at);
  const id = record.id.slice(at + 1);
  if (prefix === "card") return `approval:${id}`;
  if (prefix === "result" || prefix === "run" || prefix === "answer") return `execution:${id}`;
  return null;
}

/** One figure an area holds: a book's amount in one currency. */
export type AreaFigure = FinancialFigure;

/** What `areaMoney` says for one area: the basis Home uses and the area's figures on it. */
export interface AreaMoney {
  realized: boolean;
  figures: AreaFigure[];
}

const ORDER: readonly AreaId[] = AREAS.map((area) => area.id);

/** The one area an entry goes to: of the areas its keys are placed in, the first in table order;
 * null when no key is placed. */
function entryArea(keys: readonly string[], placed: ReadonlyMap<string, AreaId>): AreaId | null {
  let best: AreaId | null = null;
  for (const key of keys) {
    const area = placed.get(key);
    if (area && (best === null || ORDER.indexOf(area) < ORDER.indexOf(best))) best = area;
  }
  return best;
}

/** The figures of `area` on Home's basis, per book and per currency, from the entries placed
 * there; null when the summary has no basis or nothing is placed in the area. */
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
