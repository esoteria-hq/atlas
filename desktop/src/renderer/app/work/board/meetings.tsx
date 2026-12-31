// The area's meetings today: the user's meetings from now to the end of their day, not declined, in
// order; who is on each in the Calendar's own words; its brief once it is a document; and the
// Calendar's `Join` for the next one.
import type { CalendarMeeting } from "../../../api/meetings";
import { endOf, guestsOf, isAllDay, lineOf, startOf, useJoin, whoOf } from "../../calendar";
import type { Person } from "../../../api/people";
import type { Me } from "../../calendar";
import { Button } from "../../../components/ui/button";
import { ROVING_ROW } from "../../../components/use-roving-list";
import { dayEndIn } from "../../../lib/time";
import { JOIN } from "./board-words";

/** The meetings left in the user's day from `now`, not declined, in order. */
export function meetingsToday(
  meetings: readonly CalendarMeeting[],
  now: number,
  zone?: string,
): CalendarMeeting[] {
  const night = dayEndIn(now, zone);
  return meetings
    .filter(
      (m) => !m.flags?.declined && !isAllDay(m) && endOf(m, zone) > now && startOf(m, zone) < night,
    )
    .sort((a, b) => startOf(a, zone) - startOf(b, zone));
}

/** Who is on it, as the Calendar's guest line says them: "Dana Ortiz, Sam Lee and 2 others". */
export function guestWords(m: CalendarMeeting, people: readonly Person[], me: Me): string | null {
  const { named, others } = lineOf(guestsOf(whoOf(m.attendees, people, me)));
  if (named.length === 0) return null;
  return `${named.join(", ")}${others > 0 ? ` and ${others} ${others === 1 ? "other" : "others"}` : ""}`;
}

/** The brief's document, once it is one. */
export const briefOf = (m: CalendarMeeting): string | null =>
  m.brief.state === "ready" && m.brief.documentId ? m.brief.documentId : null;

/** How early the join key comes on the next meeting. */
export const JOIN_SOON_MS = 15 * 60_000;

/** Whether `m` is joinable now: it has a web link and is under way or starts within 15
 * minutes. Only the next meeting is asked. */
export function joinsNow(m: CalendarMeeting, now: number): boolean {
  const start = startOf(m);
  return (
    !!m.joinUrl && /^https?:\/\//i.test(m.joinUrl) && endOf(m) > now && start - now <= JOIN_SOON_MS
  );
}

/** The Calendar's `Join`, opening the user's own call as the Calendar does (`useJoin`). */
export function JoinKey({ meeting, now }: { meeting: CalendarMeeting; now: number }) {
  const { join } = useJoin(now);
  return (
    <Button size="sm" variant="ghost" {...ROVING_ROW} data-join="" onClick={() => join(meeting)}>
      {JOIN}
    </Button>
  );
}
