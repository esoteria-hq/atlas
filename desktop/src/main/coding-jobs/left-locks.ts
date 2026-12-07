// When the locks a coding job's turn left in its project are removed: at the turn's end, as Atlas
// starts again, and later while something still works in the project (`clearLocksLeft`).
import { clearLocksLeft } from "./side-copy";
import type { Kept } from "./turn";

/** When Atlas looks again for the locks a job left while its project wasn't still: after this,
 * twice as long each time, at most `SWEEP_AT_MOST_MS` apart. */
const SWEEP_AGAIN_MS = 5_000;
const SWEEP_AT_MOST_MS = 5 * 60_000;

export interface LeftLockPorts {
  /** The job's record as it is now: the running job's, else the one on disk. */
  current(jobId: string): Kept | null;
  keep(kept: Kept): void;
  /** Whether the job is at work, whose turn's end sweeps its locks. */
  working(jobId: string): boolean;
}

export interface LeftLocks {
  /** Removes the locks the job's turn left in its project (`turn_locks`), then forgets the turn's,
   * unless a later turn noted its own meanwhile; while something works in the project, tries again
   * later. A failure is only logged, as a job never waits on it; its next turn's end or Atlas
   * starting again tries again. Running again ends the same. */
  clear(kept: Kept): Promise<void>;
  /** Drops every try still to come, as Atlas quits. */
  stop(): void;
}

export function leftLocks(ports: LeftLockPorts): LeftLocks {
  const later = new Map<string, { timer: NodeJS.Timeout; tries: number }>();
  const again = (jobId: string) => {
    const tries = later.get(jobId)?.tries ?? 0;
    clearTimeout(later.get(jobId)?.timer);
    const timer = setTimeout(
      () => {
        const kept = ports.current(jobId);
        if (ports.working(jobId)) again(jobId);
        else if (kept) void clear(kept);
      },
      Math.min(SWEEP_AGAIN_MS * 2 ** tries, SWEEP_AT_MOST_MS),
    );
    timer.unref();
    later.set(jobId, { timer, tries: tries + 1 });
  };
  const clear = async (kept: Kept) => {
    const before = kept.turn_locks;
    if (!kept.project || !before) return;
    try {
      if (!(await clearLocksLeft(kept.project, before))) return again(kept.job_id);
    } catch (error) {
      console.warn(
        `[coding-jobs] ${kept.job_id}: clearing the locks it left failed: ${String(error)}`,
      );
      return;
    }
    later.delete(kept.job_id);
    const now = ports.current(kept.job_id);
    if (now && JSON.stringify(now.turn_locks) === JSON.stringify(before)) {
      delete now.turn_locks;
      ports.keep(now);
    }
  };
  return {
    clear,
    stop: () => {
      for (const { timer } of later.values()) clearTimeout(timer);
      later.clear();
    },
  };
}
