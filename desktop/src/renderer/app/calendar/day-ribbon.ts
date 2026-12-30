// A day laid out along its hours: how far across each meeting starts and ends, and which lane it
// takes when two overlap.
import type { CalendarMeeting } from "../../api/meetings";
import { dayWindow, endOf, isAllDay, startOf } from "./calendar-words";
import { instantOf, minutesOn, type Zone } from "../../lib/day-clock";

/** The hours a day is drawn from and to, unless something on it is earlier or later. */
const FROM = 8;
const TO = 18;
const HOUR_MS = 3_600_000;

export interface Span {
  start: number;
  end: number;
}

interface Placed<T> {
  of: T;
  /** Percent across the ribbon. */
  left: number;
  width: number;
  lane: number;
}

interface Ribbon {
  /** The first and last hour drawn, 0 to 24. */
  from: number;
  to: number;
  /** Where a time stands, in percent across; past either end it is that end. */
  at: (t: number) => number;
  /** The time a place across it stands for. */
  timeAt: (percent: number) => number;
  lanes: number;
  placed: Placed<CalendarMeeting>[];
}

/** The hour of `day` a time falls on by its clock, 0 to 24, so a day the clocks change still ends
 * at midnight; past either end it is that end. */
export function hourOn(day: Date, t: number, zone?: Zone): number {
  const [midnight, next] = dayWindow(day, zone);
  if (t <= midnight) return 0;
  return t >= next ? 24 : minutesOn(t, zone) / 60;
}

/** Lays `meetings` (one day's, all-day ones left out) along the day's hours, opened to hold
 * `also`: the time now, or a meeting not made yet. */
export function ribbonOf(
  day: Date,
  meetings: readonly CalendarMeeting[],
  also: readonly Span[] = [],
  hours: { from: number; to: number } = { from: FROM, to: TO },
  zone?: Zone,
): Ribbon {
  const [midnight, next] = dayWindow(day, zone);
  const hourOf = (t: number) => hourOn(day, t, zone);
  const timed = meetings
    .filter((m) => !isAllDay(m))
    .map((m) => ({ of: m, start: startOf(m, zone), end: endOf(m, zone) }))
    .sort((a, b) => a.start - b.start || a.end - b.end);
  const all = [...timed, ...also].filter((s) => s.end > midnight && s.start < next);
  const from = Math.floor(Math.min(hours.from, ...all.map((s) => hourOf(s.start))));
  const to = Math.ceil(Math.max(hours.to, ...all.map((s) => hourOf(s.end))));
  const at = (t: number) => Math.min(100, Math.max(0, ((hourOf(t) - from) / (to - from)) * 100));
  const freeAt: number[] = [];
  const placed = timed.map(({ of, start, end }) => {
    // A short meeting is drawn wider than its time, so the next gives it that much room.
    const until = Math.max(end, start + HOUR_MS / 2);
    const open = freeAt.findIndex((free) => free <= start);
    const lane = open === -1 ? freeAt.length : open;
    freeAt[lane] = until;
    return { of, left: at(start), width: at(end) - at(start), lane };
  });
  const timeAt = (percent: number) => {
    const minutes = Math.round((from + ((to - from) * percent) / 100) * 60);
    return instantOf(day, minutes, zone);
  };
  return { from, to, at, timeAt, lanes: Math.max(1, freeAt.length), placed };
}
