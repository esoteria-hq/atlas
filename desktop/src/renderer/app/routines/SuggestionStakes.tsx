// What a routine suggestion opened on the Routines page rests on: the people or companies, and its
// money.
import type { RoutineSuggestion } from "../../api/routines";
import { CategoryTag } from "../approvals";
import { andList, FaceStack } from "../rolodex";
import { suggestionMoney } from "./suggestion-money";

const MOST_FACES = 3;

export function SuggestionStakes({ suggestion }: { suggestion: RoutineSuggestion }) {
  const subjects = suggestion.subjects ?? [];
  const names = subjects.map((subject) => subject.name);
  const people = subjects.filter((subject) => !subject.page?.startsWith("companies/"));
  const money = suggestionMoney(suggestion);
  if (!names.length && !money) return null;
  return (
    <p
      data-suggestion-stakes=""
      title={names.length > 0 ? andList(names) : undefined}
      className="m-0 flex min-w-0 items-center gap-2.5 text-meta text-ink-2"
    >
      <FaceStack names={people.map((subject) => subject.name)} most={MOST_FACES} />
      {names.length > 0 && <span className="sr-only">{andList(names)}</span>}
      <CategoryTag figureOnly financial={money} />
    </p>
  );
}
