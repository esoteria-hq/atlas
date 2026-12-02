// What the user was shown and picked of a page's suggestions, reported to Atlas
// (.scratch/personal-suggestions/spec.md, decision 8): the labels a place shows, once a visit and
// only while it shows some (a chip already asked and hidden is not shown), and the one picked, by
// click or by voice, before it is asked. A report that fails changes nothing on the page.
import { useEffect, useRef } from "react";
import type { SuggestionPickedBy, SuggestionPlace } from "../../contract/generated";
import { type AskChip, type PageRef, placeOf } from "./page-ask";
import { useSources } from "./sources";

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
  const { reportSuggestions } = useSources();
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
    reportSuggestions.shown({ kind, id }, fresh).catch(() => undefined);
  }, [reportSuggestions, kind, id, shown]);
  return (chip, how, ask) => {
    reportSuggestions?.picked({ kind, id }, chip, how).catch(() => undefined);
    ask(chip.ask);
  };
}
