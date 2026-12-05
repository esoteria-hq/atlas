// The search over an area's full list of starters (FIX-SPEC-R6 S6, Builder B's part): R24's one
// search field above `AllStarters`, typing filters by title and by the sentence it starts with.
// And the `New` mark a new starter ends in, where `Start` sits at rest (area-starts.ts). Builder A
// passes the field as `AllStarters`' `search` and the shown starters as its list.
import { type ReactNode, useState } from "react";
import { SearchField } from "../../components/ui/search-field";

export const NEW_WORD = "New";
const FIND = "Find";
const FIND_LABEL = "Find in what Atlas does";

/** What a starter is found by. */
export interface Findable {
  id: string;
  title: string;
  say: string;
}

/** The starters whose title or sentence holds every word typed, in the order given. */
export function filterStarters<T extends Findable>(starters: readonly T[], words: string): T[] {
  const wanted = words.toLowerCase().split(/\s+/).filter(Boolean);
  if (!wanted.length) return [...starters];
  return starters.filter((one) => {
    const said = `${one.title} ${one.say}`.toLowerCase();
    return wanted.every((word) => said.includes(word));
  });
}

export function StarterSearch({
  value,
  onValue,
}: {
  value: string;
  onValue: (value: string) => void;
}) {
  return (
    <SearchField
      value={value}
      onValue={onValue}
      placeholder={FIND}
      label={FIND_LABEL}
      search={false}
      className="max-w-[360px]"
    />
  );
}

/** The field and the starters it leaves showing, for `AllStarters`. */
export function useStarterSearch<T extends Findable>(
  starters: readonly T[],
): { search: ReactNode; shown: T[] } {
  const [words, setWords] = useState("");
  return {
    search: <StarterSearch value={words} onValue={setWords} />,
    shown: filterStarters(starters, words),
  };
}

/** The word a new starter ends in where `Start` sits at rest: 12 px, the third ink. */
export function NewMark() {
  return (
    <span data-new-mark="" className="flex-none text-faint text-ink-3">
      {NEW_WORD}
    </span>
  );
}
