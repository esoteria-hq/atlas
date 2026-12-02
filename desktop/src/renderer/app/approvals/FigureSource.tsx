// R131 (RULINGS-R5-VERDICT, checkpoint 13; D-b3): where a card's figure comes from is under the
// card's existing Details, first, read only. The tag is a label and opens nothing (CategoryTag.tsx);
// the engine already sends how the figure was worked out (`FinancialView.assessment`, or the
// deal's or estimate's `how` and `source`), and the rows that say it are a receipt's own
// (`FinancialHow`, `WorthHow`), drawn here with no Wrong?, no field and no `onSay`: correcting a
// figure is a write and is not added to a card. A figure the engine sent with nothing behind it
// draws nothing, and no empty Details (engine ask V65).
import { CardFolded } from "../../components/card-frame";
import { type CategoryOf, shownValue } from "./CategoryTag";
import { FinancialHow } from "./FinancialLine";
import { WorthHow } from "./WorthLine";

/** Whether the figure a card's tag shows has a source to say under Details. */
export function hasSource(of: CategoryOf): boolean {
  const value = shownValue(of);
  if (!value) return false;
  if ("financial" in value) return !!value.financial.assessment;
  return !!(value.worth.how || value.worth.source);
}

/** The card's figure, worked out and where from, first under its Details; nothing when the tag
 * shows no figure or the engine sent none of its working. */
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
