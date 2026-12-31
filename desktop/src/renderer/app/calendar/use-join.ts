// Join: opens the invite's link in the user's browser and notes that they joined.
import { useStore } from "@nanostores/react";
import type { CalendarMeeting } from "../../api/meetings";
import { useRepZone } from "../../api/settings";
import { useJoinedStore } from "../../store/joined";
import { endOf } from "./calendar-words";

export function useJoin(now: number) {
  const joined = useJoinedStore();
  const zone = useRepZone();
  const until = useStore(joined.$until);
  return {
    inCall: new Set(Object.keys(until).filter((id) => (until[id] ?? 0) > now)),
    join: (m: CalendarMeeting) => {
      if (!m.joinUrl) return;
      window.atlas.links.open(m.joinUrl);
      joined.note(m.id, endOf(m, zone), new Date().getTime());
    },
  };
}
