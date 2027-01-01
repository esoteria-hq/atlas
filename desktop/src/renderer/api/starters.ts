// The day's starters: what an empty new chat offers from the user's day and to try, written ahead.
import { queryOptions, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useOutOfDate } from "../components/out-of-date";
import { useReachNow } from "../store/reach";
import type {
  DayStarter,
  StartersTodayResult,
  SuggestionPickedBy,
  SuggestionPlace,
  TryStarter,
} from "../../contract/generated";
import { type ChatApi, useChatApi } from "./chat-engine";
import type { AskChip } from "./page-ask";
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

const AGAIN_MS = import.meta.env.MODE === "test" ? 50 : 3_000;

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

export const startersQuery = (sources: Pick<ChatApi, "starters">, visitedAt = Date.now()) =>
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

export function useStarters(enabled = true): {
  starters: StartersTodayResult;
  /** Their reads have kept failing while Atlas writes them, so they may be out of date. */
  outOfDate: boolean;
} {
  const [visitedAt] = useState(() => Date.now());
  const open = useReachNow() === "open";
  const read = useQuery({ ...startersQuery(useChatApi(), visitedAt), enabled: enabled && open });
  const outOfDate = useOutOfDate(enabled ? [read] : []);
  return { starters: read.data ?? (read.isError ? NO_STARTERS : NOT_READ), outOfDate };
}

/** What Home's door line and an empty Needs you say: the first starter from the user's day, else
 * "What did you do today?"; `picked` reports it picked by click or by voice. */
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
