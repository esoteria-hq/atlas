// The month (old Atlas apps/desktop/src/renderer/views/atlas/CalendarScreen.tsx `DayCell` and its
// grid): six weeks from Monday, each day saying what is on it. The grid is one Tab stop: arrows
// move by day and week, Home and End to the week's ends, Page Up and Down by month.
import { type KeyboardEvent, useRef } from "react";
import type { Meeting } from "../../api/meetings";
import { Icon } from "../../components/icon";
import { cn } from "../../lib/utils";
import {
  daysFrom,
  isAllDay,
  isOver,
  meetingName,
  monthCells,
  monthName,
  onDay,
  timeOf,
} from "./calendar-words";
import { showFocus } from "../../lib/keyboard-focus";
import { nextFrame } from "../../lib/timers";

const DOW = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"] as const;

export function MonthGrid({
  y,
  mo,
  chosen,
  meetings,
  state,
  now,
  onPick,
  onMove,
}: {
  y: number;
  mo: number;
  chosen: number;
  meetings: readonly Meeting[];
  /** Reading claims nothing yet, the skeleton its sign; failed claims nothing either and shows
   * no sign, since a day it couldn't read is not a free one. */
  state: "reading" | "failed" | "ready";
  now: number;
  onPick: (day: number, open?: string | null) => void;
  /** A move to another day, perhaps in another month. */
  onMove: (to: Date) => void;
}) {
  const grid = useRef<HTMLDivElement>(null);
  const onKey = (event: KeyboardEvent<HTMLDivElement>) => {
    const at = event.target instanceof HTMLElement ? event.target.dataset.d : undefined;
    if (event.metaKey || event.ctrlKey || event.altKey || !at) return;
    const to = moveTo(new Date(y, mo, Number(at)), event.key);
    if (!to) return;
    event.preventDefault();
    onMove(to);
    nextFrame(() => {
      const day = grid.current?.querySelector(`[data-d="${to.getDate()}"]`);
      if (day instanceof HTMLElement) showFocus(day);
    });
  };
  return (
    <div className="month">
      <div className="weekdays" aria-hidden="true">
        {DOW.map((day) => (
          <span key={day}>{day}</span>
        ))}
      </div>
      <div
        ref={grid}
        className="month-days"
        role="group"
        aria-label={`${monthName(y, mo)} ${y}. Arrows move by day and week`}
        onKeyDown={onKey}
      >
        {monthCells(y, mo).map((day, i) =>
          day === 0 ? (
            <div key={`out-${i}`} className="day outside" />
          ) : (
            <DayCell
              key={day}
              date={new Date(y, mo, day)}
              now={now}
              chosen={day === chosen}
              meetings={onDay(meetings, y, mo, day)}
              state={state}
              onPick={(open) => onPick(day, open)}
            />
          ),
        )}
      </div>
    </div>
  );
}

/** Where a key moves the chosen day, or null for a key that moves nothing. */
function moveTo(from: Date, key: string): Date | null {
  const weekday = (from.getDay() + 6) % 7;
  const by: Record<string, number> = {
    ArrowLeft: -1,
    ArrowRight: 1,
    ArrowUp: -7,
    ArrowDown: 7,
    Home: -weekday,
    End: 6 - weekday,
  };
  if (key in by)
    return new Date(from.getFullYear(), from.getMonth(), from.getDate() + (by[key] ?? 0));
  if (key !== "PageUp" && key !== "PageDown") return null;
  const mo = from.getMonth() + (key === "PageUp" ? -1 : 1);
  const last = new Date(from.getFullYear(), mo + 1, 0).getDate();
  return new Date(from.getFullYear(), mo, Math.min(from.getDate(), last));
}

function DayCell({
  date,
  now,
  chosen,
  meetings,
  state,
  onPick,
}: {
  date: Date;
  now: number;
  chosen: boolean;
  meetings: readonly Meeting[];
  state: "reading" | "failed" | "ready";
  onPick: (open?: string | null) => void;
}) {
  const away = daysFrom(date.getTime(), now);
  const full = date.toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric" });
  const calls = meetings.filter((m) => !isAllDay(m)).length;
  const said =
    state !== "ready"
      ? ""
      : meetings.length
        ? `${calls ? `${calls} meeting${calls === 1 ? "" : "s"}` : "no meetings"}${meetings.length > calls ? `, ${meetings.length - calls} all day` : ""}`
        : "nothing scheduled";
  const shown = meetings.length > 2 ? 1 : 2;
  return (
    <div
      className={cn(
        "day",
        away === 0 && "today",
        chosen && "chosen",
        away < 0 && "past-day",
        meetings.length > 0 && "has-meetings",
      )}
    >
      <button
        type="button"
        className="day-key"
        data-d={date.getDate()}
        tabIndex={chosen ? 0 : -1}
        aria-label={`${full}${away === 0 ? ", today" : ""}${said ? `, ${said}` : ""}`}
        aria-current={away === 0 ? "date" : undefined}
        aria-pressed={chosen}
        onClick={() => onPick()}
      />
      <span className="day-number" aria-hidden="true">
        {date.getDate()}
      </span>
      {state === "reading" && <i className="relative h-2.5 w-3/5 rounded-[6px] bg-paper-3" />}
      {meetings.slice(0, shown).map((m) => (
        <button
          key={m.id}
          type="button"
          tabIndex={-1}
          className={cn("day-bar", isOver(m, now) && "over", isAllDay(m) && "all-day")}
          title={`${m.offCalendar ? "Recorded, not on your calendar: " : ""}${timeOf(m)}, ${meetingName(m)}`}
          onClick={(event) => {
            event.stopPropagation();
            onPick(m.id);
          }}
        >
          {m.offCalendar && <Icon name="mic" size="xs" />}
          <span className="tabular-nums">{timeOf(m)}</span>
        </button>
      ))}
      {meetings.length > shown && <span className="day-more">+{meetings.length - shown} more</span>}
    </div>
  );
}
