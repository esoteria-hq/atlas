// Calendars: a day's timeline, a week of them, and a month grid. Times are hours of the day as
// numbers (9.5 is half past nine); dates are `YYYY-MM-DD`.
import type { ReactNode } from "react";
import { placed } from "./place";

export interface DayEvent {
  start: number;
  end: number;
  title: string;
  flag?: boolean;
  free?: boolean;
  selected?: boolean;
}

export interface WeekEvent extends DayEvent {
  date: string;
}

export interface MonthEvent {
  date: string;
  title: string;
}

const HOUR = 44;
const clock = (hour: number): string => {
  const whole = Math.floor(hour);
  const minutes = Math.round((hour - whole) * 60);
  const shown = whole % 12 === 0 ? 12 : whole % 12;
  return `${shown}${minutes ? `:${String(minutes).padStart(2, "0")}` : ""}${whole < 12 ? "am" : "pm"}`;
};

function Timeline(props: {
  start: number;
  end: number;
  events: DayEvent[];
  mark?: { at: number; label: string };
  hours: boolean;
}): ReactNode {
  const top = (hour: number): number => (hour - props.start) * HOUR;
  const hours: number[] = [];
  for (let hour = Math.ceil(props.start); hour <= props.end; hour += 1) hours.push(hour);
  return (
    <div
      className="ac-timeline"
      style={{ height: (props.end - props.start) * HOUR, marginLeft: props.hours ? 48 : 0 }}
    >
      {hours.map((hour) => (
        <div key={hour} className="ac-hour-line" style={{ top: top(hour) }}>
          {props.hours && <span className="ac-hour">{clock(hour)}</span>}
        </div>
      ))}
      {props.events.map((event, index) => (
        <div
          key={index}
          className="ac-event"
          data-flag={event.flag === true}
          data-free={event.free === true}
          data-selected={event.selected === true}
          style={{
            top: top(event.start),
            height: Math.max(18, (event.end - event.start) * HOUR - 2),
          }}
          title={`${clock(event.start)}–${clock(event.end)} ${event.title}`}
        >
          {event.title}
        </div>
      ))}
      {props.mark && (
        <div className="ac-mark" style={{ top: top(props.mark.at) }}>
          <span>{props.mark.label}</span>
        </div>
      )}
    </div>
  );
}

export function DayView(props: {
  start: number;
  end: number;
  events: DayEvent[];
  mark?: { at: number; label: string };
}): ReactNode {
  return (
    <div {...placed(props)}>
      <Timeline {...props} hours />
    </div>
  );
}

const DAY = 86_400_000;
const parse = (date: string): number => Date.parse(`${date}T00:00:00Z`);
const iso = (at: number): string => new Date(at).toISOString().slice(0, 10);
const weekday = (at: number): string =>
  new Date(at).toLocaleDateString("en-US", { weekday: "short", timeZone: "UTC" });

/** Seven days from the Monday of `week` (any date in it). */
export function WeekView(props: {
  week: string;
  start: number;
  end: number;
  events: WeekEvent[];
  today?: string;
  now?: number;
}): ReactNode {
  const given = parse(props.week);
  const monday = given - ((new Date(given).getUTCDay() + 6) % 7) * DAY;
  const days = [0, 1, 2, 3, 4, 5, 6].map((offset) => iso(monday + offset * DAY));
  return (
    <div
      style={{ display: "grid", gridTemplateColumns: "48px repeat(7, minmax(0, 1fr))" }}
      {...placed(props)}
    >
      <div />
      {days.map((day) => (
        <div key={day} className={`ac-cal-head${day === props.today ? " ac-cal-today" : ""}`}>
          {weekday(parse(day))} <span className="ac-cal-num">{Number(day.slice(8))}</span>
        </div>
      ))}
      <div style={{ position: "relative" }}>
        {Array.from({ length: Math.floor(props.end - props.start) + 1 }, (_, index) => (
          <span key={index} className="ac-hour" style={{ top: index * HOUR, left: 0 }}>
            {clock(props.start + index)}
          </span>
        ))}
      </div>
      {days.map((day) => (
        <Timeline
          key={day}
          start={props.start}
          end={props.end}
          events={props.events.filter((event) => event.date === day)}
          mark={
            day === props.today && props.now !== undefined
              ? { at: props.now, label: "Now" }
              : undefined
          }
          hours={false}
        />
      ))}
    </div>
  );
}

/** The month of `month` (`YYYY-MM`), weeks from Monday. */
export function MonthView(props: {
  month: string;
  events: MonthEvent[];
  today?: string;
}): ReactNode {
  const first = parse(`${props.month}-01`);
  const start = first - ((new Date(first).getUTCDay() + 6) % 7) * DAY;
  const days: string[] = [];
  for (let at = start; days.length < 42; at += DAY) days.push(iso(at));
  const weeks = days.slice(35).some((day) => day.startsWith(props.month)) ? 6 : 5;
  return (
    <div
      className="ac-cal"
      style={{ gridTemplateColumns: "repeat(7, minmax(0, 1fr))" }}
      {...placed(props)}
    >
      {days.slice(0, 7).map((day) => (
        <div key={`h${day}`} className="ac-cal-head">
          {weekday(parse(day))}
        </div>
      ))}
      {days.slice(0, weeks * 7).map((day) => (
        <div
          key={day}
          className={`ac-cal-day${day.startsWith(props.month) ? "" : " ac-cal-out"}${day === props.today ? " ac-cal-today" : ""}`}
        >
          <span className="ac-cal-num">{Number(day.slice(8))}</span>
          {props.events
            .filter((event) => event.date === day)
            .map((event, index) => (
              <div key={index} className="ac-event" title={event.title}>
                {event.title}
              </div>
            ))}
        </div>
      ))}
    </div>
  );
}
