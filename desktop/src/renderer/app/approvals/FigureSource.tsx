// Where a card's figure comes from, first under the card's Details, read only.
import { CardFolded } from "../../components/card-frame";
import { type CategoryOf, shownValue } from "./CategoryTag";
import { FinancialHow } from "./FinancialLine";
import { WorthHow } from "./WorthLine";

export function hasSource(of: CategoryOf): boolean {
  const value = shownValue(of);
  if (!value) return false;
  if ("financial" in value) return !!value.financial.assessment;
  return !!(value.worth.how || value.worth.source);
}

/** Draws nothing when the tag shows no figure or the engine sent none of its working. */
export function FigureSource({ of }: { of: CategoryOf }) {
  const value = shownValue(of);
  if (!value || !hasSource(of)) return null;
  return (
    <CardFolded first>
      <div data-figure-source="" className="text-meta">
        {"financial" in value ? (
          <FinancialHow value={value.financial} book={value.book} />
        ) : (
          <WorthHow worth={value.worth} />
        )}
      </div>
    </CardFolded>
  );
}
