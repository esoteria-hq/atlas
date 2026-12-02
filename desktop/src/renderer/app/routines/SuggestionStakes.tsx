// What a routine suggestion opened on the Routines page rests on: the faces and names of the people
// or companies its evidence names, and its money as every row draws it. Nothing when the engine
// sends neither (a pipeline read, a money app).
import type { RoutineSuggestion } from "../../api/routines";
import { CategoryTag } from "../approvals";
import { andList, initials } from "../rolodex";
import { suggestionMoney } from "./suggestion-money";

/** The most faces drawn before the names, as an area page's tile draws them. */
const MOST_FACES = 2;

export function SuggestionStakes({ suggestion }: { suggestion: RoutineSuggestion }) {
  const names = (suggestion.subjects ?? []).map((subject) => subject.name);
  const money = suggestionMoney(suggestion);
  if (!names.length && !money) return null;
  return (
    <p
      data-suggestion-stakes=""
      className="m-0 flex min-w-0 items-center gap-2 text-meta text-ink-2"
    >
      {names.length > 0 && (
        <span className="flex flex-none gap-1" aria-hidden="true">
          {names.slice(0, MOST_FACES).map((name) => (
            <span
              key={name}
              data-face=""
              className="grid size-6 flex-none place-items-center rounded-full bg-paper text-label font-medium text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
            >
              {initials(name)}
            </span>
          ))}
        </span>
      )}
      {names.length > 0 && <span className="min-w-0 flex-1 truncate">{andList(names)}</span>}
      <CategoryTag figureOnly financial={money} />
    </p>
  );
}
