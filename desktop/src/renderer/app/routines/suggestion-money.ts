// A routine suggestion's money as every row draws money (CategoryTag).
import type { FinancialView } from "../../../contract/generated";
import { isRecord } from "../../../shared/narrow";

/**
 * A routine suggestion's money, read defensively; null when the engine sends none the desktop can
 * read.
 */
export function suggestionMoney(opening: object): FinancialView | null {
  const figure: unknown = Reflect.get(opening, "figure");
  if (!isRecord(figure)) return null;
  const { book, amount_cents: cents, currency } = figure;
  if ((book !== "grow" && book !== "save") || typeof cents !== "number") return null;
  if (typeof currency !== "string") return null;
  return {
    status: "assessed",
    revision: 0,
    assessed_revision: null,
    eligible: true,
    category: book,
    amount_cents: cents,
    currency,
    cadence: null,
    outcome_id: null,
    assessment: null,
    error: null,
  };
}
