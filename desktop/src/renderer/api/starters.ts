// The day's starters (`starters.today`; .scratch/personal-suggestions/spec.md, decision 6): what an
// empty new chat offers from the user's day and to try, which Atlas writes ahead. The read never
// waits on the model; while Atlas writes them it says `preparing`, and the window reads again
// every few seconds until it doesn't. The engine bounds that: one call goes at a time, a failed
// one isn't asked again for a minute, and a written one fits the day, so `preparing` ends with
// the call. When starters are owed but their call waits out an interval (a change of who the user
// is a few seconds ago, a failed call), the read says `again_in`, and the window reads again then,
// within `OWED_WITHIN_MS` of the visit. Read again on each visit, as the day's facts move.
import { queryOptions, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useOutOfDate } from "../components/out-of-date";
import type {
  DayStarter,
  StartersTodayResult,
  SuggestionPickedBy,
  SuggestionPlace,
  TryStarter,
} from "../../contract/generated";
import type { AskChip } from "./page-ask";
import { type AtlasSources, useSources } from "./sources";
import { usePlaceReports } from "./suggestion-reports";

/** Where the day's starters are shown, as they are reported shown and picked. */
export const STARTERS_PLACE: SuggestionPlace = { kind: "starters", id: "" };

/** A starter as the suggestion it is reported as: from the day by its words, which it asks; to try
 * by its label, asking the start of its sentence. */
export const fromDayChip = ({ icon, words }: DayStarter): AskChip => ({
  icon,
  label: words,
  ask: words,
});
export const toTryChip = ({ icon, label, starts }: TryStarter): AskChip => ({
  icon,
  label,
  ask: starts,
});

/** How often the window reads again while Atlas writes the starters; at once under test. */
const AGAIN_MS = import.meta.env.MODE === "test" ? 50 : 3_000;

/** None written: the pages fall back to their own lines. */
export const NO_STARTERS: StartersTodayResult = {
  from_day: [],
  to_try: [],
  written: false,
  preparing: false,
};

/** The longest a visit waits for starters Atlas owes it: the minute after a change of who the
 * user is, and the call after it. A longer wait is the next visit's. */
const OWED_WITHIN_MS = 3 * 60_000;

export const STARTERS_KEY = ["starters"] as const;

export const startersQuery = (sources: Pick<AtlasSources, "starters">, visitedAt = Date.now()) =>
  queryOptions({
    queryKey: STARTERS_KEY,
    queryFn: () => sources.starters(),
    staleTime: 0,
    retry: false,
    refetchOnWindowFocus: false,
    refetchInterval: (query) => againAfter(query.state.data, visitedAt),
  });

/** When a visit that began at `visitedAt` reads the starters again after `read`: every few seconds
 * while Atlas writes them, once when starters it owes may be written if that falls within
 * `OWED_WITHIN_MS` of the visit, else never. */
export function againAfter(
  read: StartersTodayResult | undefined,
  visitedAt: number,
  now = Date.now(),
): number | false {
  if (read?.preparing) return AGAIN_MS;
  if (read?.again_in == null) return false;
  const wait = Math.max(AGAIN_MS, read.again_in * 1000);
  return now + wait - visitedAt <= OWED_WITHIN_MS ? wait : false;
}

/** Not read yet: as while Atlas writes them, so a new chat shows no fixed line before its first
 * read says whether any will come. */
const NOT_READ: StartersTodayResult = { ...NO_STARTERS, preparing: true };

export function useStarters(): {
  starters: StartersTodayResult;
  /** Their reads have kept failing while Atlas writes them, so they may be out of date. */
  outOfDate: boolean;
} {
  const [visitedAt] = useState(() => Date.now());
  const read = useQuery(startersQuery(useSources(), visitedAt));
  const outOfDate = useOutOfDate([read]);
  return { starters: read.data ?? (read.isError ? NO_STARTERS : NOT_READ), outOfDate };
}

/** What Home's door line and an empty Needs you say: the first starter from the user's day, else
 * "What did you do today?" (ESO-159); a starter reported shown once a visit, and `picked` reports
 * it picked by click or by voice (the fixed line reports nothing). */
export function useDayAsk(): { words: string; picked: (how: SuggestionPickedBy) => void } {
  const first = useStarters().starters.from_day[0];
  const chip = first ? fromDayChip(first) : null;
  const pick = usePlaceReports(STARTERS_PLACE, chip ? [chip] : []);
  return {
    words: chip?.label ?? "What did you do today?",
    picked: (how) => {
      if (chip) pick(chip, how, () => undefined);
    },
  };
}
