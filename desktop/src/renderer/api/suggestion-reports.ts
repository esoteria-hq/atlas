// What the user was shown and picked of a page's suggestions, reported to Atlas; a failed report
// changes nothing.
import { useEffect, useRef } from "react";
import type { SuggestionPickedBy, SuggestionPlace } from "../../contract/generated";
import { useChatApi } from "./chat-engine";
import { type AskChip, type PageRef, placeOf } from "./page-ask";

const APART = "\u0000";

/** Reports what `left` shows on `page` once a visit; returns how a chip is picked there. */
export function useSuggestionReports(
  page: PageRef,
  left: readonly AskChip[],
): (chip: AskChip, how: SuggestionPickedBy, ask: (question: string) => void) => void {
  return usePlaceReports(placeOf(page), left);
}

/** Reports what `left` shows in `place` once a visit (the day's starters', `{kind: "starters"}`);
 * returns how a chip is picked there. */
export function usePlaceReports(
  { kind, id }: SuggestionPlace,
  left: readonly AskChip[],
): (chip: AskChip, how: SuggestionPickedBy, ask: (question: string) => void) => void {
  const { reportSuggestions } = useChatApi();
  const shown = left.map((chip) => chip.label).join(APART);
  const reported = useRef<{ place: string; labels: Set<string> } | null>(null);
  useEffect(() => {
    if (!reportSuggestions || !shown) return;
    const place = `${kind}${APART}${id}`;
    if (reported.current?.place !== place) reported.current = { place, labels: new Set() };
    const seen = reported.current.labels;
    const fresh = shown.split(APART).filter((label) => !seen.has(label));
    if (fresh.length === 0) return;
    for (const label of fresh) seen.add(label);
    reportSuggestions
      .shown({ kind, ...(id !== undefined ? { id } : {}) }, fresh)
      .catch(() => undefined);
  }, [reportSuggestions, kind, id, shown]);
  return (chip, how, ask) => {
    reportSuggestions
      ?.picked({ kind, ...(id !== undefined ? { id } : {}) }, chip, how)
      .catch(() => undefined);
    ask(chip.ask);
  };
}
