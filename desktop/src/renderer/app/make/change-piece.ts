// A change to an opened piece, from the press until its new version is on screen.
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import type { QueuedComment } from "../files/ReviewCommentsTray";
import { jobWorks, useTasks } from "../session";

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
 * Follows a change. A job counts as its own only when newer than the piece it changes: the list
 * this starts from can still be the last job's, which reads as working and then as over. `over` is
 * true once that job has ended and the files were read again after it: a piece with no new version
 * by then gets none, since a version is kept before its job ends.
 */
export function useChange(session: string | null, reread: () => Promise<unknown>) {
  const [changing, setChanging] = useState<Changing | null>(null);
  const read = useTasks({ sessionId: changing?.session ?? session, running: !!changing });
  const jobs = (read.data?.tasks ?? []).filter((task) => !task.parent_id);
  const its = changing
    ? jobs.filter((job) => job.created_at > changing.newestAt && !changing.earlier.has(job.id))
    : [];
  const ended = useQuery({
    queryKey: ["make-change-over", changing?.id],
    enabled: its.length > 0 && !jobWorks(its),
    queryFn: async () => {
      await reread();
      return true;
    },
    staleTime: Infinity,
  });
  return {
    changing,
    setChanging,
    over: !!changing && ended.data === true,
    earlier: new Set(jobs.map((job) => job.id)),
  };
}
