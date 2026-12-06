// The area's meetings today (FIX-SPEC-AREAS 4.2): the user's meetings from now to the end of their
// day, not declined, in order; who is on each in the Calendar's own words; its brief once it is a
// document; and the Calendar's `Join` for the next one.
import type { Meeting } from "../../../api/meetings";
import { endOf, guestsOf, isAllDay, lineOf, startOf, useJoin, whoOf } from "../../calendar";
import type { Person } from "../../../api/people";
import type { Me } from "../../calendar";
import { Button } from "../../../components/ui/button";
import { ROVING_ROW } from "../../../components/use-roving-list";
import { JOIN } from "./board-words";

/** The meetings left in the user's day from `now`, not declined, in order. */
export function meetingsToday(meetings: readonly Meeting[], now: number): Meeting[] {
  const night = new Date(now);
  night.setHours(24, 0, 0, 0);
  return meetings
    .filter((m) => !m.declined && !isAllDay(m) && endOf(m) > now && startOf(m) < night.getTime())
    .sort((a, b) => startOf(a) - startOf(b));
}

/** Who is on it, as the Calendar's guest line says them: "Dana Ortiz, Sam Lee and 2 others". */
export function guestWords(m: Meeting, people: readonly Person[], me: Me): string | null {
  const { named, others } = lineOf(guestsOf(whoOf(m.attendees, people, me)));
  if (named.length === 0) return null;
  return `${named.join(", ")}${others > 0 ? ` and ${others} ${others === 1 ? "other" : "others"}` : ""}`;
}

/** Up to three of its guests who have a Rolodex page, as the Calendar names them (V-R6): their
 * faces lead the tile's foot. */
export function guestFaces(m: Meeting, people: readonly Person[], me: Me): string[] {
  return guestsOf(whoOf(m.attendees, people, me))
    .known.slice(0, MOST_FACES)
    .map((w) => w.name);
}

/** The most attendees' faces a start shows for a meeting. */
export const MOST_FACES = 3;

/** The brief's document, once it is one. */
export const briefOf = (m: Meeting): string | null =>
  m.brief.state === "ready" && m.brief.documentId ? m.brief.documentId : null;

/** How early the join key comes on the next meeting (A-R57). */
export const JOIN_SOON_MS = 15 * 60_000;

/** Whether `m` is joinable now (A-R57): it has a web link and is under way or starts within 15
 * minutes. Only the next meeting is asked. */
export function joinsNow(m: Meeting, now: number): boolean {
  const start = startOf(m);
  return (
    !!m.joinUrl && /^https?:\/\//i.test(m.joinUrl) && endOf(m) > now && start - now <= JOIN_SOON_MS
  );
}

/** The Calendar's `Join`, opening the user's own call as the Calendar does (`useJoin`). */
export function JoinKey({ meeting, now }: { meeting: Meeting; now: number }) {
  const { join } = useJoin(now);
  return (
    <Button size="sm" variant="ghost" {...ROVING_ROW} data-join="" onClick={() => join(meeting)}>
      {JOIN}
    </Button>
  );
}
