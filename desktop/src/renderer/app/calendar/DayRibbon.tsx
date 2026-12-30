// The day as a picture: its hours across, each meeting where and as long as it is with who it is
// with on it, and the hours already gone turned to print. It says nothing its list doesn't, so a
// screen reader has the list.
import { type PointerEvent as ReactPointerEvent, useRef, useState } from "react";
import type { CalendarMeeting } from "../../api/meetings";
import { untilLetGo } from "../../lib/until-let-go";
import { cn } from "../../lib/utils";
import { FaceStack } from "../rolodex";
import { daysFrom, isAllDay, isOn, isOver, meetingName, timeOf } from "./calendar-words";
import { ribbonOf, type Span } from "./day-ribbon";
import { clockIn, dayStart, type Zone } from "../../lib/day-clock";
import "./ribbon.css";

const hourWords = (hour: number) => {
  const h = hour % 24;
  return `${h % 12 || 12}${h === 0 || h === 12 || hour === 24 ? (h < 12 ? " am" : " pm") : ""}`;
};

/** The hours stay open this far either side of now, so its line and clock never sit on an edge. */
const ROOM_MS = 45 * 60_000;

const STEP_MS = 15 * 60_000;
const snapped = (t: number) => Math.round(t / STEP_MS) * STEP_MS;

export function DayRibbon({
  day,
  now,
  zone,
  meetings,
  facesOf,
  openId = null,
  slot = null,
  onSlot,
  low = false,
  hours: open,
  onPick,
}: {
  day: Date;
  now: number;
  zone?: Zone;
  meetings: readonly CalendarMeeting[];
  facesOf?: ((m: CalendarMeeting) => readonly string[]) | undefined;
  openId?: string | null;
  /** The time a new meeting would take. */
  slot?: Span | null;
  /** Pulls that time along the day, or its end; a press on a free hour brings it there. The time
   * fields say and set the same, so it is the pointer's alone. */
  onSlot?: (slot: Span) => void;
  /** Half its height: an empty day, or inside a form. */
  low?: boolean;
  /** The hours it opens on, when not a working day's. */
  hours?: { from: number; to: number };
  onPick?: ((m: CalendarMeeting) => void) | undefined;
}) {
  const away = daysFrom(dayStart(day, zone), now, zone);
  const today = away === 0;
  const track = useRef<HTMLDivElement>(null);
  /** The hours as they stood when the pull began: they don't move under the hand. */
  const [held, setHeld] = useState<{ from: number; to: number } | null>(null);
  const { from, to, at, timeAt, lanes, placed } = ribbonOf(
    day,
    meetings,
    held
      ? []
      : [...(today ? [{ start: now - ROOM_MS, end: now + ROOM_MS }] : []), ...(slot ? [slot] : [])],
    held ?? open,
    zone,
  );
  const timeUnder = (clientX: number) => {
    const box = track.current?.getBoundingClientRect();
    if (!box?.width) return null;
    return timeAt(Math.min(100, Math.max(0, ((clientX - box.left) / box.width) * 100)));
  };
  const take = (event: ReactPointerEvent<HTMLDivElement>) => {
    const t = timeUnder(event.clientX);
    if (event.button !== 0 || t === null || !slot || !onSlot) return;
    event.preventDefault();
    const on = event.target instanceof Element ? event.target : null;
    const edge = !!on?.closest("[data-slot-end]");
    const inside = !!on?.closest(".ribbon-slot");
    const [first, last] = [timeAt(0), timeAt(100)];
    const long = slot.end - slot.start;
    const by = inside ? t - slot.start : long / 2;
    let taken = slot;
    const put = (next: Span) => {
      if (next.start === taken.start && next.end === taken.end) return;
      taken = next;
      onSlot(next);
    };
    const pull = (t: number) => {
      if (edge)
        return put({
          start: slot.start,
          end: Math.min(last, Math.max(slot.start + STEP_MS, snapped(t))),
        });
      const start = Math.max(first, Math.min(last - long, snapped(t - by)));
      put({ start, end: start + long });
    };
    setHeld({ from, to });
    if (!inside) pull(t);
    untilLetGo({
      move: ({ clientX }) => {
        const under = timeUnder(clientX);
        if (under !== null) pull(under);
      },
      drop: () => setHeld(null),
      back: () => {
        setHeld(null);
        put(slot);
      },
    });
  };
  const gone = today ? at(now) : away < 0 ? 100 : 0;
  const allDay = meetings.some(isAllDay);
  const hours = Array.from({ length: to - from + 1 }, (_, i) => from + i);
  // Twelve hours or more leave no room for a word at each.
  const every = hours.length > 12 ? 2 : 1;
  return (
    <div
      aria-hidden="true"
      className={cn("ribbon", low && "low", held && "pulling")}
      data-lanes={low ? 1 : Math.min(lanes, 3)}
    >
      <div
        ref={track}
        onPointerDown={onSlot && take}
        className={cn("ribbon-track", onSlot && "pulls")}
        title={onSlot ? "Drag to set the time" : undefined}
      >
        <span className="ribbon-gone" style={{ width: `${gone}%` }} />
        {hours.slice(1, -1).map((hour, i) => (
          <i
            key={hour}
            className="ribbon-hour"
            style={{ left: `${((i + 1) / (hours.length - 1)) * 100}%` }}
          />
        ))}
        {allDay && <span className="ribbon-all-day" />}
        {placed.map(({ of: m, left, width, lane }) => (
          <button
            key={m.id}
            data-raw="tile"
            type="button"
            tabIndex={-1}
            title={`${timeOf(m, zone)}, ${meetingName(m)}`}
            // Hidden from a screen reader, so it must never hold the focus.
            onMouseDown={(event) => event.preventDefault()}
            onClick={onPick && (() => onPick(m))}
            className={cn(
              "ribbon-meeting",
              isOver(m, now, zone) && "over",
              isOn(m, now) && "on",
              m.id === openId && "open",
            )}
            style={{
              left: `${left}%`,
              width: `${width}%`,
              top: `calc(${(lane / lanes) * 100}% + ${low ? 4 : 6}px)`,
              height: `calc(${100 / lanes}% - ${low ? 8 : 12}px)`,
            }}
          >
            <span className="ribbon-words">
              {facesOf && <FaceStack names={facesOf(m)} most={1} />}
              <span className="ribbon-name">{meetingName(m)}</span>
            </span>
          </button>
        ))}
        {slot && (
          <span
            className="ribbon-slot"
            style={{ left: `${at(slot.start)}%`, width: `${at(slot.end) - at(slot.start)}%` }}
          >
            {onSlot && <i data-slot-end="" />}
          </span>
        )}
        {today && <span className="ribbon-now" style={{ left: `${gone}%` }} />}
      </div>
      <div className="ribbon-hours">
        {hours.map((hour, i) =>
          i % every ? null : (
            <span
              key={hour}
              data-near={
                today && Math.abs((i / (hours.length - 1)) * 100 - gone) < 8 ? "" : undefined
              }
              style={{ left: `${(i / (hours.length - 1)) * 100}%` }}
            >
              {hourWords(hour)}
            </span>
          ),
        )}
        {today && (
          <span
            className="ribbon-clock"
            style={{
              left: `${gone}%`,
              // In the day's first and last minutes there is no more day to open.
              ...(gone < 4
                ? { transform: "none" }
                : gone > 96
                  ? { transform: "translateX(-100%)" }
                  : {}),
            }}
          >
            {clockIn(now, zone)}
          </span>
        )}
      </div>
    </div>
  );
}
