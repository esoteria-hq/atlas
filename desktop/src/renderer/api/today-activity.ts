// Today's completed activity, read across Trail pages as far back as today goes: what every page
// that says how much was handled today counts (`useHandledToday`).
import { useEffect } from "react";
import { dayStartIn } from "../lib/time";
import { useMinute } from "../lib/use-now";
import { useTodayRecords } from "./home-results";
import { useRepZone } from "./settings";
import { isQuiet, type TrailEntry, useTrail } from "./trail";

/** What Atlas did for the user, as every page counts it: sent, done without a card, or worth
 * something. An answer in a chat isn't one. */
export const wasHandled = (record: TrailEntry): boolean =>
  !record.display?.live &&
  record.kind === "did" &&
  !!(
    record.flags?.out ||
    record.flags?.wentWithoutCard ||
    (record.value?.worth && record.value.worth !== "answer")
  );

/** How many things Atlas handled today, on the user's own clock: the one count behind every
 * "handled today" and the Done tab, from the records Home reads for its own list. */
export function useHandledToday(): number {
  const start = dayStartIn(useMinute(), useRepZone());
  const records = useTodayRecords().data ?? [];
  return records.filter((one) => wasHandled(one) && one.at && Date.parse(one.at) >= start).length;
}

export function useTodayActivity() {
  const trail = useTrail();
  const pages = trail.data?.pages ?? [];
  const now = useMinute();
  const start = dayStartIn(now, useRepZone());
  const last = pages.at(-1);
  const oldest = last?.records.filter((record) => !record.display?.live && record.at).at(-1)?.at;
  const more =
    trail.hasNextPage &&
    !trail.isFetching &&
    !trail.isFetchNextPageError &&
    (!oldest || Date.parse(oldest) >= start);
  const { fetchNextPage } = trail;
  const cursor = last?.next;
  useEffect(() => {
    if (more) void fetchNextPage();
  }, [more, cursor, fetchNextPage]);
  const records = pages
    .flatMap((page) => page.records)
    .filter((record) => !record.display?.live && record.at && Date.parse(record.at) >= start);
  return {
    acted: records.filter(wasHandled),
    quiet: records.filter((record) => isQuiet(record) && !record.flags?.wentWithoutCard),
    answered: records.filter((record) => record.value?.worth === "answer").length,
  };
}
