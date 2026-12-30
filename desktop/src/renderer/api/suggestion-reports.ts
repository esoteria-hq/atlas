// What the user was shown and picked of a page's suggestions, reported to Atlas; a failed report
// changes nothing.
import { useEffect, useState } from "react";
import type { SuggestionPickedBy, SuggestionPlace } from "../../contract/generated";
import { useChatApi } from "./chat-engine";
import { type AskChip, type PageRef, placeOf } from "./page-ask";

const APART = "\u0000";

/** What was reported already of one place, kept by the page where what shows it moves about. */
export class Reported {
  private place: string | null = null;
  private labels = new Set<string>();

  /** Those of `labels` not reported in `place` before, which from now on are. */
  fresh(place: string, labels: readonly string[]): string[] {
    if (this.place !== place) this.labels = new Set();
    this.place = place;
    const fresh = labels.filter((label) => !this.labels.has(label));
    for (const label of fresh) this.labels.add(label);
    return fresh;
  }
}

/** Reports what `left` shows on `page` once a visit; returns how a chip is picked there. */
export function useSuggestionReports(
  page: PageRef,
  left: readonly AskChip[],
  reported: Reported,
): (chip: AskChip, how: SuggestionPickedBy, ask: (question: string) => void) => void {
  return usePlaceReports(placeOf(page), left, reported);
}

/** Reports what `left` shows in `place` once a visit (the day's starters', `{kind: "starters"}`);
 * returns how a chip is picked there. */
export function usePlaceReports(
  { kind, id }: SuggestionPlace,
  left: readonly AskChip[],
  kept?: Reported,
): (chip: AskChip, how: SuggestionPickedBy, ask: (question: string) => void) => void {
  const { reportSuggestions } = useChatApi();
  const shown = left.map((chip) => chip.label).join(APART);
  const [own] = useState(() => new Reported());
  const reported = kept ?? own;
  useEffect(() => {
    if (!reportSuggestions || !shown) return;
    const fresh = reported.fresh(`${kind}${APART}${id}`, shown.split(APART));
    if (fresh.length === 0) return;
    reportSuggestions
      .shown({ kind, ...(id !== undefined ? { id } : {}) }, fresh)
      .catch(() => undefined);
  }, [reportSuggestions, kind, id, shown, reported]);
  return (chip, how, ask) => {
    reportSuggestions
      ?.picked({ kind, ...(id !== undefined ? { id } : {}) }, chip, how)
      .catch(() => undefined);
    ask(chip.ask);
  };
}
