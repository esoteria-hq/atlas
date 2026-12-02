// Join (old Atlas apps/desktop/src/renderer/lib/meeting-live.ts `joinCall`): opens the invite's
// link in the rep's browser and notes that they joined, which the Calendar and the meeting's page
// both show as In the call until it ends.
import { useStore } from "@nanostores/react";
import type { Meeting } from "../../api/meetings";
import { useJoinedStore } from "../../store/joined";
import { endOf } from "./calendar-words";

export function useJoin(now: number) {
  const joined = useJoinedStore();
  const until = useStore(joined.$until);
  return {
    /** The meetings the rep joined from Atlas that haven't ended. */
    inCall: new Set(Object.keys(until).filter((id) => (until[id] ?? 0) > now)),
    join: (m: Meeting) => {
      if (!m.joinUrl) return;
      window.atlas.links.open(m.joinUrl);
      joined.note(m.id, endOf(m), new Date().getTime());
    },
  };
}
