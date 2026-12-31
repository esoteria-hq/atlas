// The search over an area's list of starters (`StartGallery`): one search field whose words filter
// by title and by the sentence it starts with, plus the `New` mark a new starter ends in.
import { SearchField } from "../../components/ui/search-field";

export const NEW_WORD = "New";
const FIND = "Find";
const FIND_LABEL = "Find in what Atlas does";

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

export function NewMark() {
  return (
    <span data-new-mark="" className="flex-none text-faint text-ink-3">
      {NEW_WORD}
    </span>
  );
}
