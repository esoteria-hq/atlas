// A change to an opened piece, from the press until its new version comes or doesn't.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { QueuedComment } from "../files/ReviewCommentsTray";
import { jobWorks, useTasks } from "../session";
import { changeCame, giveBack } from "./asides";

/** A change on its way: what was asked, so nothing typed is lost if it doesn't come. */
export interface Changing {
  /** One press, one change. */
  readonly id: string;
  readonly session: string;
  readonly piece: string;
  readonly startedAt: number;
  /** When the piece's newest version was made, and how many it had. */
  readonly newestAt: number;
  readonly count: number;
  /** The chat's jobs before it, which say nothing of this one. */
  readonly earlier: ReadonlySet<string>;
  readonly line: string;
  readonly words: string;
  readonly comments: readonly QueuedComment[];
}

/** A change as it is sent, stamped with the time. */
export const begun = (asked: Omit<Changing, "startedAt">): Changing => ({
  ...asked,
  startedAt: Date.now(),
});

/**
 * Follows one change, on whatever page of Make the user is. A job counts as its own only when newer
 * than the piece it changes: the list this starts from can still be the last job's, which reads as
 * working and then as over. Once its job has ended the files are read again: a version is kept
 * before its job ends, so a piece with no new one by then gets none.
 */
export function FollowChange({
  change,
  versionsNow,
}: {
  change: Changing;
  versionsNow: (piece: string) => Promise<number>;
}): null {
  const queries = useQueryClient();
  const jobs = useTasks({ sessionId: change.session, running: true }).data?.tasks ?? [];
  const its = jobs.filter(
    (job) => !job.parent_id && job.created_at > change.newestAt && !change.earlier.has(job.id),
  );
  useQuery({
    queryKey: ["make-change-over", change.id],
    enabled: its.length > 0 && !jobWorks(its),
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
