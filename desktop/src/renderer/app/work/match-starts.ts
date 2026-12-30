// What the words in the ask box are about: the starts they name, best first. Typing lights them
// where they stand, so the box and the page's starts are one thing. Read here, in the same frame.
import type { Area, Starter } from "./areas";

/** Words that say nothing of what the user is after. */
const PLAIN = new Set(
  (
    "about all and any are ask can could did does for from get give have how into its just let " +
    "make many me more much need new not now our out please should show some tell than that the " +
    "their them then there they this through today want was were what when where which who why " +
    "will with would you your"
  ).split(" "),
);

const LEAST = 3;

const wordsOf = (said: string) =>
  said
    .toLowerCase()
    .split(/[^\p{L}\p{N}]+/u)
    .filter(Boolean);

/** "invoices" and "invoice" are one word here. */
const stem = (word: string) => (word.length > 4 && word.endsWith("s") ? word.slice(0, -1) : word);

/** The words in `said` that say what it is about. */
const wantedIn = (said: string) =>
  wordsOf(said)
    .filter((word) => word.length >= LEAST && !PLAIN.has(word))
    .map(stem);

/** The ids of `starts` that `said` names, by how many of its words each holds; empty for none. A
 * word in the title counts for more than one in the sentence it starts with. */
export function matchStarts(
  starts: readonly Pick<Starter, "id" | "title" | "say">[],
  said: string,
): ReadonlyMap<string, number> {
  const wanted = wantedIn(said);
  const found = new Map<string, number>();
  if (!wanted.length) return found;
  for (const start of starts) {
    const title = wordsOf(start.title);
    const say = wordsOf(start.say);
    let score = 0;
    for (const word of wanted) {
      if (title.some((one) => one.startsWith(word))) score += 2;
      else if (say.some((one) => one.startsWith(word))) score += 1;
    }
    if (score > 0) found.set(start.id, score);
  }
  return found;
}

/** `starts` with those `found` names first, the rest in the order they were. */
export const matchedFirst = <T extends Pick<Starter, "id">>(
  starts: readonly T[],
  found: ReadonlyMap<string, number>,
): T[] =>
  found.size
    ? [...starts].sort((a, b) => (found.get(b.id) ?? 0) - (found.get(a.id) ?? 0))
    : [...starts];

/** Which of `areas` the words are about, by its own names and the starts `found` in each; -1 for
 * none. */
export function areaCalled(
  areas: readonly Pick<Area, "label" | "also">[],
  found: readonly ReadonlyMap<string, number>[],
  said: string,
): number {
  const wanted = wantedIn(said);
  const weights = areas.map((area, i) => {
    const names = [area.label, ...area.also].flatMap(wordsOf);
    const named = wanted.filter((word) => names.some((name) => name.startsWith(word))).length;
    return named * 3 + Math.max(0, ...(found[i]?.values() ?? []));
  });
  const most = Math.max(...weights);
  return most > 0 ? weights.indexOf(most) : -1;
}
