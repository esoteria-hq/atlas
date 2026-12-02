// A routine suggestion's money as every row draws money (CategoryTag), on an area page's tile and
// on the Routines page's opened suggestion alike.
import type { FinancialView } from "../../../contract/generated";
import { isRecord } from "../../../shared/narrow";

/** A routine suggestion's money (the engine's `figure`: the largest open deal behind its
 * evidence), read defensively, as the researched figure every row's money is drawn from
 * (CategoryTag): none when the engine sends none or one the desktop cannot read. */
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
