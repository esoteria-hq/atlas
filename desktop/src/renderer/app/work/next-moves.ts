// An area's openings (from routine suggestions) and its starters.
import type { RoutineSuggestion } from "../../api/routines";
import type { Area, ListedStarter } from "./areas";
import { areaOfSuggestion } from "./area-of";

export interface NextMoves {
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

/** A starter's words as its row prints them: whole, or `“Find me …”`. */
export const quoted = (starter: Pick<ListedStarter, "say" | "whole">) =>
  starter.whole ? `“${starter.say}”` : `“${starter.say.trimEnd()} …”`;

/** The engine's `what` as a sentence: a capital first and a full stop last, when it has neither. */
export function asSentence(words: string): string {
  const trimmed = words.trim();
  if (!trimmed) return trimmed;
  const capital = trimmed.charAt(0).toUpperCase() + trimmed.slice(1);
  return /[.!?…]$/.test(capital) ? capital : `${capital}.`;
}
