// Where a card's figure comes from is under the card's existing Details, first, read only. The tag
// is a label and opens nothing (CategoryTag.tsx); the engine already sends how the figure was
// worked out (`FinancialView.assessment`, or the deal's or estimate's `how` and `source`), and the
// rows that say it are a receipt's own (`FinancialHow`, `WorthHow`): correcting a figure is a write
// and is not added to a card. A figure the engine sent with nothing behind it draws nothing, and no
// empty Details (engine ask V65).
import type { FinancialView } from "../../../contract/generated";
import { CardFolded } from "../../components/card-frame";
import { type CategoryOf, shownValue } from "./CategoryTag";
import { FinancialHow, hasFigure } from "./FinancialLine";
import { WorthHow } from "./WorthLine";

function unknownAmountFinancial(of: CategoryOf): FinancialView | null {
  const f = of.financial;
  if (
    !f ||
    !f.eligible ||
    (f.category !== "grow" && f.category !== "save") ||
    hasFigure(f) ||
    !f.assessment
  )
    return null;
  return f;
}

export function hasSource(of: CategoryOf): boolean {
  const value = shownValue(of);
  if (!value) return unknownAmountFinancial(of) !== null;
  if ("financial" in value) return !!value.financial.assessment;
  return !!(value.worth.note?.how || value.worth.note?.source);
}

/** One-line goal (or fallback reason) behind a monetary financial assessment. */
function financialGoalOf(of: CategoryOf): string | null {
  const value = shownValue(of);
  if (!value || !("financial" in value)) return null;
  const assessment = value.financial.assessment;
  if (!assessment) return null;
  return assessment.goal.trim() || assessment.reason.trim() || null;
}

/** Shows why a monetary financial figure matters directly on the card face. */
export function FigureGoal({ of }: { of: CategoryOf }) {
  const goal = financialGoalOf(of);
  if (!goal) return null;
  return (
    <p
      data-figure-goal=""
      className="m-0 text-meta leading-[1.45] text-ink-3 select-text [overflow-wrap:anywhere]"
    >
      <span className="text-ink-3">Why it matters </span>
      <span data-content="" className="font-medium text-ink">
        {goal}
      </span>
    </p>
  );
}

/** Draws nothing when the tag shows no figure (unless a researched Grow/Save card explains why its
 * amount is unknown) or the engine sent none of its working. */
export function FigureSource({ of }: { of: CategoryOf }) {
  const value = shownValue(of);
  const unknown = value ? null : unknownAmountFinancial(of);
  if ((!value && !unknown) || !hasSource(of)) return null;
  return (
    <CardFolded first>
      <div data-figure-source="" className="text-meta">
        {unknown ? (
          <FinancialHow value={unknown} />
        ) : value && "financial" in value ? (
          <FinancialHow value={value.financial} />
        ) : value ? (
          <WorthHow worth={value.worth} />
        ) : null}
      </div>
    </CardFolded>
  );
}
