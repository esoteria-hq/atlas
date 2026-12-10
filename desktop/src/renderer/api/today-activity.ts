// Today's completed activity, read across Trail pages for Needs you's daily count (Done today).
import { useEffect } from "react";
import { useMinute } from "../lib/use-now";
import { isQuiet, useTrail } from "./trail";

export function useTodayActivity() {
  const trail = useTrail();
  const pages = trail.data?.pages ?? [];
  const now = useMinute();
  const start = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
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
    acted: records.filter(
      (record) =>
        record.kind === "did" &&
        (record.flags?.out ||
          record.flags?.wentWithoutCard ||
          (record.value?.worth && record.value.worth !== "answer")),
    ),
    quiet: records.filter((record) => isQuiet(record) && !record.flags?.wentWithoutCard),
    answered: records.filter((record) => record.value?.worth === "answer").length,
  };
}
