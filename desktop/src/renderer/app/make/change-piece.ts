// A change to an opened piece, from the press until its new version comes or doesn't.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { QueuedComment } from "../files/ReviewCommentsTray";
import { jobWaitsOnUser, jobWorks, useTasks } from "../session";
import { changeCame, giveBack } from "./asides";

/** A change on its way: what was asked, so nothing typed is lost if it doesn't come. */
export interface Changing {
  /** One press, one change. */
  readonly id: string;
  readonly session: string;
  readonly piece: string;
  readonly startedAt: number;
  /** When Atlas had the message; null until then. */
  readonly landedAt: number | null;
  /** How many versions the piece had. */
  readonly count: number;
  /** The chat's jobs before it, whose drafts are not this change's. */
  readonly earlier: ReadonlySet<string>;
  readonly line: string;
  readonly words: string;
  readonly comments: readonly QueuedComment[];
}

/** A change as it is sent, stamped with the time. */
export const begun = (asked: Omit<Changing, "startedAt" | "landedAt">): Changing => ({
  ...asked,
  startedAt: Date.now(),
  landedAt: null,
});

/** A read this long after the message landed was asked after it too. */
const READ_AFTER_MS = 1_000;

/**
 * Follows one change, on whatever page of Make the user is. By the time Atlas has the message it
 * has made a job for it, or added it to the one still going, so in a read asked after that the
 * chat's newest job is this change's; an older read says nothing of it. Once that job has ended the
 * files are read again: a version is kept before its job ends, so a piece with no new one by then
 * gets none. One that waits on the user's answer hasn't ended.
 */
export function FollowChange({
  change,
  versionsNow,
}: {
  change: Changing;
  versionsNow: (piece: string) => Promise<number>;
}): null {
  const queries = useQueryClient();
  const read = useTasks({ sessionId: change.session, running: true });
  const jobs = read.data?.tasks ?? [];
  const after = change.landedAt !== null && read.dataUpdatedAt > change.landedAt + READ_AFTER_MS;
  useQuery({
    queryKey: ["make-change-over", change.id],
    enabled: after && jobs.length > 0 && !jobWorks(jobs) && !jobWaitsOnUser(jobs),
    queryFn: async () => {
      const came = (await versionsNow(change.piece)) > change.count;
      if (came) changeCame(queries, change);
      else giveBack(queries, change);
      return came;
    },
    staleTime: Infinity,
  });
  return null;
}
