// A keyed Compose press may publish events before its answer names their session. Those events
// already reached the pill, so following the session starts after them.
import type { SessionEvent } from "../contract/generated";

export type EarlyEvents = ReadonlyMap<string, ReadonlySet<number>>;

type Listen = (listener: (event: SessionEvent) => void) => () => void;

/** Runs `ask`, handing it the numbers of the events heard for each session until it settles. */
export async function hearingEarly<T>(
  listen: Listen,
  ask: (early: EarlyEvents) => Promise<T>,
): Promise<T> {
  const early = new Map<string, Set<number>>();
  const stop = listen(({ session_id, seq }) => {
    const seen = early.get(session_id) ?? new Set<number>();
    seen.add(seq);
    early.set(session_id, seen);
  });
  try {
    return await ask(early);
  } finally {
    stop();
  }
}

/** The last event already heard after `latest`: the contiguous run only, never past a gap. */
export function lastHeard(early: EarlyEvents | undefined, session: string, latest: number): number {
  const seen = early?.get(session);
  let seq = latest;
  while (seen?.has(seq + 1)) seq++;
  return seq;
}
