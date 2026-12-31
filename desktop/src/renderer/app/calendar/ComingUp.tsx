// The next meetings after the chosen day, side by side under it, each on its day: a quiet day
// still says what is on, and a press walks there.
import type { RefObject } from "react";
import type { CalendarMeeting } from "../../api/meetings";
import type { Person } from "../../api/people";
import { useRepZone } from "../../api/settings";
import { DayLeaf } from "../../components/face";
import { Icon } from "../../components/icon";
import { FaceStack } from "../rolodex";
import { dayName, meetingName, startOf, timeOf } from "./calendar-words";
import { dayOf } from "../../lib/day-clock";
import { useMe } from "./MeetingGuests";
import { namesOf } from "./MeetingLeaf";
import { guestsOf, whoOf } from "./meeting-people";

/** Two rows of four; a window with room for one row shows the first four. */
const COMING_SHOWN = 8;

/** The user's next meeting on one line, at the end of the day's own, once the lane has been walked
 * away from it; gone while the meeting itself is whole in view (`data-seen`, use-day-walk.ts). */
export function NextUp({
  m,
  on,
  now,
  chip,
  onPick,
}: {
  m: CalendarMeeting | null;
  /** The day the lane stands on: a meeting on another says which. */
  on: Date;
  now: number;
  chip: RefObject<HTMLButtonElement | null>;
  onPick: (m: CalendarMeeting) => void;
}) {
  const zone = useRepZone();
  if (!m) return null;
  const at = startOf(m, zone);
  const here = dayOf(at, zone).getTime() === on.getTime();
  const day = here ? "" : `${dayName(at, now, zone)}, `;
  return (
    <button
      ref={chip}
      type="button"
      data-raw="tile"
      className="next-up"
      aria-label={`Next: ${meetingName(m)}, ${day}${timeOf(m, zone)}`}
      onClick={() => onPick(m)}
    >
      <span className="next-when">
        {day}
        {timeOf(m, zone)}
      </span>
      <span data-content="" className="next-name">
        {meetingName(m)}
      </span>
      <Icon name="right" size="xs" />
    </button>
  );
}

export function ComingUp({
  rows,
  meetings,
  now,
  people,
  onPick,
}: {
  meetings: readonly CalendarMeeting[];
  now: number;
  people: readonly Person[];
  onPick: (m: CalendarMeeting) => void;
  /** The rows it keeps room for, filled or not. */
  rows: 1 | 2;
}) {
  const me = useMe();
  const zone = useRepZone();
  // Its room is kept: the day over it stays the size it was as the lane is walked.
  if (meetings.length === 0) return <div className="coming-up" data-rows={rows} />;
  const shown = meetings.slice(0, COMING_SHOWN);
  return (
    <section aria-label="Coming up" className="coming-up" data-rows={rows}>
      <ul>
        {shown.map((m) => {
          const at = dayOf(startOf(m, zone), zone);
          return (
            <li key={m.id}>
              <button type="button" data-raw="row" className="coming" onClick={() => onPick(m)}>
                <DayLeaf
                  day={String(at.getDate())}
                  over={at.toLocaleDateString("en-US", { weekday: "short" })}
                />
                <span className="sr-only">{dayName(startOf(m, zone), now, zone)}</span>
                <span data-content="" className="coming-words">
                  <span className="coming-name">{meetingName(m)}</span>
                  <span className="coming-time">{timeOf(m, zone)}</span>
                </span>
                <FaceStack names={namesOf(guestsOf(whoOf(m.attendees, people, me)))} most={2} />
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
