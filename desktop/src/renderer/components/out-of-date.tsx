// A view that follows live work keeps what it last read while its reads fail and goes on reading;
// once they have kept failing it says, quietly, that what it shows may be out of date.
import type { UseQueryResult } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { cn } from "../lib/utils";
import { after } from "../lib/timers";
import { useShownReach } from "../store/reach";

/** What of a followed read tells whether it keeps failing. */
export type FollowedRead = Pick<UseQueryResult<unknown>, "data" | "isError" | "errorUpdatedAt">;

/** The reads fail this long, and this many times in a row, before the view says so. 30 s is the
 * desktop's own wait for one answer, so one slow read never shows it; three in a row is the floor
 * for a view read every 15 s or less often, where 30 s is only two reads. */
export const OUT_OF_DATE_AFTER_MS = 30_000;
export const OUT_OF_DATE_AFTER_FAILURES = 3;

/** The view's reads failing in a row: since the first failed, how many have, and the last one's
 * time, which tells the next failure from the same one drawn again. */
type Failing = { since: number; failures: number; last: number };

/** Whether the view's reads, holding something read before, have failed for
 * `OUT_OF_DATE_AFTER_MS` and `OUT_OF_DATE_AFTER_FAILURES` times in a row; false again at the next
 * read that succeeds. Never while the top bar says Atlas can't be reached: it says it (R192). */
export function useOutOfDate(reads: readonly FollowedRead[]): boolean {
  const failed = reads.filter((read) => read.isError && read.data !== undefined);
  const last = failed.length ? Math.max(...failed.map((read) => read.errorUpdatedAt)) : null;
  const [failing, setFailing] = useState<Failing | null>(null);
  let now = failing;
  if (last === null) now = null;
  else if (!failing) now = { since: last, failures: 1, last };
  else if (failing.last !== last) now = { ...failing, failures: failing.failures + 1, last };
  if (now !== failing) setFailing(now);
  const due =
    now && now.failures >= OUT_OF_DATE_AFTER_FAILURES ? now.since + OUT_OF_DATE_AFTER_MS : null;
  const [reached, setReached] = useState<number | null>(null);
  useEffect(() => {
    if (due === null) return;
    return after(Math.max(0, due - Date.now()), () => setReached(due));
  }, [due]);
  const offline = useShownReach() === "offline";
  return due !== null && reached === due && !offline;
}

/** The words, quiet, under or beside what may be out of date. */
export function OutOfDateNote({ className }: { className?: string }) {
  return (
    <p
      role="status"
      aria-label="Out of date"
      data-stale=""
      className={cn("m-0 text-meta text-ink-3", className)}
    >
      This may be out of date. Atlas will refresh it when it can.
    </p>
  );
}

/** The note, drawn once `reads` are out of date (`useOutOfDate`). */
export function OutOfDate({
  reads,
  className,
}: {
  reads: readonly FollowedRead[];
  className?: string;
}) {
  return useOutOfDate(reads) ? <OutOfDateNote className={className} /> : null;
}
