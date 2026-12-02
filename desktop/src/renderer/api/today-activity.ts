// Today's completed activity, read across Trail pages for Needs you's daily count (Done today).
import { useEffect } from "react";
import { isQuiet } from "../app/trail/trail-words";
import { useTrail } from "./trail";

export function useTodayActivity() {
  const trail = useTrail();
  const pages = trail.data?.pages ?? [];
  // eslint-disable-next-line react/purity -- a clock read in render, until ESO-308 moves it to useNow
  const now = new Date();
  const start = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const last = pages.at(-1);
  const oldest = last?.records.filter((record) => !record.live && record.at).at(-1)?.at;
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
    .filter((record) => !record.live && record.at && Date.parse(record.at) >= start);
  return {
    acted: records.filter(
      (record) =>
        record.kind === "did" &&
        (record.out || record.wentWithoutCard || (record.worth && record.worth !== "answer")),
    ),
    quiet: records.filter((record) => isQuiet(record) && !record.wentWithoutCard),
    answered: records.filter((record) => record.worth === "answer").length,
  };
}
