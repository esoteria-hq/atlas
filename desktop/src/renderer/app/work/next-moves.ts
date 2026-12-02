// What an area's openings and starters are (FIX-SPEC-R6 S6, R160; since FIX-SPEC-AREAS, `Atlas
// noticed` draws the openings and `Start something` the starters, so the starter rows are gone). An Opening is about this person's
// work and carries what Atlas saw; today its one source is `routine.suggestions` (engine ask 4,
// `can.suggestions`, adds the rest; needs Vivek, V28). A Starter is what a test proves Atlas does
// here (S1). The two never share the section: with any opening, the first is the row and the rest
// wait their turn; with none, the starters are the rows. `can.list` and `can.suggestions` are not
// in the generated contract yet, so the interim reads below are the only ones (S24).
import type { RoutineSuggestion } from "../../api/routines";
import type { Area, ListedStarter } from "./areas";
import { areaOfSuggestion } from "./area-of";

export interface NextMoves {
  /** The one opening on the page, the first of the area's in the engine's order. */
  opening: RoutineSuggestion | null;
  /** The area's other openings, in order: each takes the row once the one before is settled. */
  waiting: RoutineSuggestion[];
  /** The area's starters this profile can list, in table order. */
  starters: ListedStarter[];
}

export function nextFor(
  area: Pick<Area, "id">,
  suggestions: readonly RoutineSuggestion[],
  starters: readonly ListedStarter[],
): NextMoves {
  const mine = suggestions.filter((s) => areaOfSuggestion(s.id) === area.id);
  return { opening: mine[0] ?? null, waiting: mine.slice(1), starters: [...starters] };
}

/** A starter's words as its row prints them: whole, or its first words then an ellipsis
 * character, `“Find me …”`. */
export const quoted = (starter: Pick<ListedStarter, "say" | "whole">) =>
  starter.whole ? `“${starter.say}”` : `“${starter.say.trimEnd()} …”`;

/** The engine's `what` as a sentence (R212): a capital first and a full stop last, when its own
 * string has neither. */
export function asSentence(words: string): string {
  const trimmed = words.trim();
  if (!trimmed) return trimmed;
  const capital = trimmed.charAt(0).toUpperCase() + trimmed.slice(1);
  return /[.!?…]$/.test(capital) ? capital : `${capital}.`;
}
