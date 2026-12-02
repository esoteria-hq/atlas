// Meetings the rep joined from Atlas (old Atlas apps/desktop/src/renderer/lib/meeting-live.ts
// `noteJoined`, `joinedLive`; old Atlas ADR-1851), kept for as long as the main window is open so
// the Calendar and a meeting's page agree the rep is in the call. Until the recorder can hear the
// call, pressing Join is the only sign of it, so it holds until the meeting ends (two hours on, for
// a meeting with no end Atlas can read).
import { map } from "nanostores";
import { createContext, use } from "react";

const NO_END_HOLD_MS = 2 * 60 * 60_000;

export interface Joined {
  /** Meeting id to when its hold ends (ms). */
  $until: ReturnType<typeof map<Record<string, number>>>;
  /** The rep pressed Join on a meeting ending at `endMs`. */
  note(meetingId: string, endMs: number, now: number): void;
}

export function createJoined(): Joined {
  const $until = map<Record<string, number>>({});
  return {
    $until,
    note: (meetingId, endMs, now) =>
      $until.setKey(
        meetingId,
        Number.isFinite(endMs) && endMs > now ? endMs : now + NO_END_HOLD_MS,
      ),
  };
}

export const JoinedContext = createContext<Joined | null>(null);

export function useJoinedStore(): Joined {
  const joined = use(JoinedContext);
  if (!joined) throw new Error("useJoinedStore outside the main window");
  return joined;
}
