// The week as seven days side by side, each meeting where it falls down its day. A meeting opens
// its page, a day's name opens the day, and a free hour pressed or pulled is a new meeting.
import type { CSSProperties } from "react";
import type { CalendarMeeting } from "../../api/meetings";
import { nextFrame } from "../../lib/timers";
import { cn } from "../../lib/utils";
import { FaceStack } from "../rolodex";
import {
  dayWindow,
  daysFrom,
  isAllDay,
  isOver,
  meetingName,
  onDay,
  timeOf,
  timeSpan,
} from "./calendar-words";
import { dayStart, type Zone } from "../../lib/day-clock";
import { ribbonOf, type Span } from "./day-ribbon";
import { useFreeHour } from "./free-hour";

/** An hour is this tall at the least; a window with more room gives it more. */
const HOUR_PX = 46;
const NOW_ROOM_MS = 30 * 60_000;

/** The Monday of a day's week. */
export const mondayOf = (day: Date) =>
  new Date(day.getFullYear(), day.getMonth(), day.getDate() - ((day.getDay() + 6) % 7));

/** In a window too low for all its hours, the week opens on now, or on its first meeting. */
function startInSight(week: HTMLDivElement | null) {
  if (!week) return;
  // The page takes its height a frame after the week is in it.
  return nextFrame(() => {
    const mark = week.querySelector(".week-now") ?? week.querySelector(".week-meeting");
    if (!mark || week.scrollHeight <= week.clientHeight) return;
    const down = mark.getBoundingClientRect().top - week.getBoundingClientRect().top;
    week.scrollTop += down - week.clientHeight / 2;
  });
}

const hourWords = (hour: number) => `${hour % 12 || 12} ${hour % 24 < 12 ? "am" : "pm"}`;

export function WeekGrid({
  day,
  now,
  zone,
  meetings,
  facesOf,
  making = null,
  onMake,
  onDayPick,
  onOpen,
}: {
  /** Any day of the week shown. */
  day: Date;
  now: number;
  zone: Zone;
  meetings: readonly CalendarMeeting[];
  facesOf: (m: CalendarMeeting) => readonly string[];
  /** The time the New meeting form is open on. */
  making?: Span | null;
  /** Absent where the user can't make a meeting. */
  onMake?: ((slot: Span) => void) | undefined;
  onDayPick: (day: Date) => void;
  onOpen: (m: CalendarMeeting) => void;
}) {
  const monday = mondayOf(day);
  const days = Array.from({ length: 7 }, (_, i) => {
    const date = new Date(monday.getFullYear(), monday.getMonth(), monday.getDate() + i);
    const list = onDay(meetings, date.getFullYear(), date.getMonth(), date.getDate(), zone);
    return { date, list, away: daysFrom(dayStart(date, zone), now, zone) };
  });
  // One set of hours for the whole week, opened by its earliest and latest meeting, and by now.
  const spans = days.map(({ date, list, away }) =>
    ribbonOf(
      date,
      list,
      away === 0 ? [{ start: now - NOW_ROOM_MS, end: now + NOW_ROOM_MS }] : [],
      undefined,
      zone,
    ),
  );
  const from = Math.min(...spans.map((span) => span.from));
  const to = Math.max(...spans.map((span) => span.to));
  const hours = Array.from({ length: to - from }, (_, i) => from + i);
  const allDay = Math.max(...days.map(({ list }) => list.filter(isAllDay).length));
  const room: CSSProperties & Record<`--${string}`, number | string> = {
    "--hours": to - from,
    "--hour-least": `${HOUR_PX}px`,
    "--all-day": allDay,
  };
  return (
    <div ref={startInSight} className="week" role="group" aria-label="The week" style={room}>
      <span className="week-corner" />
      {days.map(({ date, away }) => (
        <button
          key={date.getTime()}
          data-raw="tile"
          type="button"
          className={cn("week-day", away === 0 && "today", away < 0 && "past")}
          aria-label={date.toLocaleDateString("en-US", {
            weekday: "long",
            month: "long",
            day: "numeric",
          })}
          onClick={() => onDayPick(date)}
        >
          {date.toLocaleDateString("en-US", { weekday: "short" })} <b>{date.getDate()}</b>
        </button>
      ))}
      {allDay > 0 && (
        <>
          <span className="week-hour">All day</span>
          {days.map(({ date, list }) => (
            <span key={date.getTime()} className="flex min-w-0 flex-col gap-1 pb-1.5">
              {list.filter(isAllDay).map((m) => (
                <button
                  key={m.id}
                  data-raw="tile"
                  type="button"
                  className="week-all-day"
                  onClick={() => onOpen(m)}
                >
                  {meetingName(m)}
                </button>
              ))}
            </span>
          ))}
        </>
      )}
      <div aria-hidden="true" className="week-hours">
        {hours.map((hour) => (
          <span
            key={hour}
            className="week-hour"
            style={{ top: `${((hour - from) / hours.length) * 100}%` }}
          >
            {hourWords(hour)}
          </span>
        ))}
      </div>
      {days.map(({ date, list, away }) => (
        <WeekDay
          key={date.getTime()}
          date={date}
          list={list}
          away={away}
          now={now}
          zone={zone}
          from={from}
          to={to}
          facesOf={facesOf}
          making={making}
          onMake={onMake}
          onOpen={onOpen}
        />
      ))}
    </div>
  );
}

function WeekDay({
  date,
  list,
  away,
  now,
  zone,
  from,
  to,
  facesOf,
  making,
  onMake,
  onOpen,
}: {
  date: Date;
  list: readonly CalendarMeeting[];
  away: number;
  now: number;
  zone: Zone;
  from: number;
  to: number;
  facesOf: (m: CalendarMeeting) => readonly string[];
  making: Span | null;
  onMake: ((slot: Span) => void) | undefined;
  onOpen: (m: CalendarMeeting) => void;
}) {
  const { at, timeAt, lanes, placed } = ribbonOf(date, list, [], { from, to }, zone);
  const [start, end] = dayWindow(date, zone);
  const gone = away < 0 ? 100 : away === 0 && now >= start && now < end ? at(now) : 0;
  const { slot, hand } = useFreeHour(
    { start: timeAt(0), end: timeAt(100), meetings: list, now },
    ({ clientY }, ground) => timeAt(((clientY - ground.top) / ground.height) * 100),
    onMake,
  );
  const shown = making && making.start >= start && making.start < end ? making : slot;
  return (
    <div {...hand} className={cn("week-column", onMake && "makes")}>
      <span aria-hidden="true" className="week-gone" style={{ height: `${gone}%` }} />
      {away === 0 && <span aria-hidden="true" className="week-now" style={{ top: `${gone}%` }} />}
      {placed.map(({ of: m, left, width, lane }) => (
        <button
          key={m.id}
          data-raw="tile"
          data-on-hours=""
          type="button"
          title={`${timeOf(m, zone)}, ${meetingName(m)}`}
          aria-label={`${timeOf(m, zone)}, ${meetingName(m)}`}
          onClick={() => onOpen(m)}
          className={cn("week-meeting", isOver(m, now, zone) && "over")}
          style={{
            top: `calc(${left}% + 1px)`,
            height: `calc(${width}% - 2px)`,
            left: `calc(${(lane / lanes) * 100}% + 3px)`,
            width: `calc(${100 / lanes}% - 6px)`,
          }}
        >
          <span className="week-words">
            <FaceStack names={facesOf(m)} className="week-faces" />
            <span className="week-name">{meetingName(m)}</span>
          </span>
        </button>
      ))}
      {shown && (
        <span
          aria-hidden="true"
          data-light="dawn"
          className="week-slot"
          style={{ top: `${at(shown.start)}%`, height: `${at(shown.end) - at(shown.start)}%` }}
        >
          {timeSpan(shown.start, shown.end, zone)}
        </span>
      )}
    </div>
  );
}
