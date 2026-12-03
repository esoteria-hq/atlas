// A calendar in words and days (old Atlas apps/desktop/src/renderer/views/atlas/CalendarData.ts,
// MeetingRecord.ts `hm` and lib/today-meetings.ts `titleLine`; old Atlas ADR-638, ADR-1854): the
// month's cells, a day's meetings, today's next call, when a meeting is said to be, and when Join
// is offered.
import { clockAt } from "../../../shared/clock-words";
import type { Meeting } from "../../api/meetings";
import { dayKeyOf, daysFrom, weekdayDateOf } from "../../lib/time";

export { daysFrom };

/** How early Join is offered on a call that isn't today's next. */
const JOIN_EARLY_MS = 15 * 60_000;

export const startOf = (m: Meeting) => Date.parse(m.start);
export const endOf = (m: Meeting) => Date.parse(m.end);
/** A whole-day event is a marker, not a call. */
export const isAllDay = (m: Meeting) => !!m.allDay || endOf(m) - startOf(m) >= 23 * 3_600_000;
export const isOver = (m: Meeting, now: number) => now >= endOf(m);
export const isOn = (m: Meeting, now: number) =>
  !isAllDay(m) && now >= startOf(m) && now < endOf(m);

/** "10:00" in the working day, "7:30 pm" outside it. */
export function timeOfDay(t: number): string {
  const d = new Date(t);
  const h = d.getHours();
  const said = `${h % 12 || 12}:${String(d.getMinutes()).padStart(2, "0")}`;
  return h < 7 || h >= 19 ? `${said} ${h < 12 ? "am" : "pm"}` : said;
}
export const timeOf = (m: Meeting) => (isAllDay(m) ? "All day" : timeOfDay(startOf(m)));

/** "Today", "Tomorrow", "Yesterday", "In 4 days", "3 days ago". */
export function awayWord(n: number): string {
  if (n === 0) return "Today";
  if (n === 1) return "Tomorrow";
  if (n === -1) return "Yesterday";
  return n < 0 ? `${-n} days ago` : `In ${n} days`;
}

/** The day as a stat says it: "Today", "Tomorrow", "Yesterday", else "Mon Sep 28". */
export function dayName(t: number, now: number): string {
  const n = daysFrom(t, now);
  return n === 0 ? "Today" : n === 1 ? "Tomorrow" : n === -1 ? "Yesterday" : weekdayDateOf(t);
}

export const monthName = (y: number, mo: number, form: "long" | "short" = "long") =>
  new Date(y, mo, 1).toLocaleDateString("en-US", { month: form });

/** A meeting's name: its title, else who is on it. */
export const meetingName = (m: Meeting) =>
  m.title.trim() || m.attendees.find((a) => a.trim())?.trim() || "Meeting";

/** Monday first, always six weeks: the month's day numbers, 0 for a cell outside it. */
export function monthCells(y: number, mo: number): number[] {
  const lead = (new Date(y, mo, 1).getDay() + 6) % 7;
  const length = new Date(y, mo + 1, 0).getDate();
  const cells = [...Array<number>(lead).fill(0), ...Array.from({ length }, (_, i) => i + 1)];
  while (cells.length < 42) cells.push(0);
  return cells;
}

/** The month's own days, as a window of time. */
export const monthWindow = (y: number, mo: number): [number, number] => [
  new Date(y, mo, 1).getTime(),
  new Date(y, mo + 1, 1).getTime(),
];

/** One day's meetings: a whole-day event first, then by start. A whole-day event is on every day
 * its dates cover. */
export function onDay(list: readonly Meeting[], y: number, mo: number, d: number): Meeting[] {
  const key = new Date(y, mo, d).getTime();
  const ymd = dayKeyOf(new Date(y, mo, d));
  return list
    .filter((m) =>
      m.allDay ? m.allDay.from <= ymd && ymd < m.allDay.to : daysFrom(startOf(m), key) === 0,
    )
    .sort(
      (a, b) =>
        Number(isAllDay(b)) - Number(isAllDay(a)) || startOf(a) - startOf(b) || endOf(a) - endOf(b),
    );
}

/** Today's next call: the first not over. A call that crossed midnight is still today's while it
 * is on, and a call (someone on it, or a link) comes before a block with no one on it. */
export function nextToday(list: readonly Meeting[], now: number): Meeting | null {
  const d = new Date(now);
  const carried = list.filter((m) => isOn(m, now) && daysFrom(startOf(m), now) < 0);
  const open = [...carried, ...onDay(list, d.getFullYear(), d.getMonth(), d.getDate())].filter(
    (m) => !isAllDay(m) && !isOver(m, now),
  );
  return open.find((m) => !!m.joinUrl || m.attendees.length > 0) ?? open[0] ?? null;
}

/** "in 20 min", "at 11 am today", "tomorrow at 10 am", "on Mon Sep 28 at 3 pm". "On now" only
 * when the rep joined it from Atlas. */
export function whenWord(m: Meeting, now: number, live = false): string {
  const s = startOf(m);
  const n = daysFrom(s, now);
  if (isAllDay(m))
    return n === 0 ? "all day today" : n === 1 ? "all day tomorrow" : `all day ${weekdayDateOf(s)}`;
  if (isOn(m, now) && n < 0) return live ? "on now" : `started at ${clockAt(s)}`;
  if (n === 0) {
    if (isOver(m, now)) return `ended at ${clockAt(endOf(m))}`;
    if (now >= s) return live ? "on now" : `started at ${clockAt(s)}`;
    const mins = Math.max(1, Math.round((s - now) / 60_000));
    return mins <= 60 ? `in ${mins} min` : `at ${clockAt(s)} today`;
  }
  if (n === 1) return `tomorrow at ${clockAt(s)}`;
  if (n === -1) return `yesterday at ${clockAt(s)}`;
  return `on ${weekdayDateOf(s)} at ${clockAt(s)}`;
}

export const webLink = (url: string | null | undefined): url is string =>
  !!url && /^https?:\/\//i.test(url);

/** Join is offered on today's next call, the one on now, or one starting within 15 minutes, when
 * the invite carries a web link. */
export const joinable = (m: Meeting, now: number, next: Meeting | null) =>
  webLink(m.joinUrl) &&
  (daysFrom(startOf(m), now) === 0 || isOn(m, now)) &&
  !isOver(m, now) &&
  (m.id === next?.id || isOn(m, now) || startOf(m) - now <= JOIN_EARLY_MS);

/** Today, from midnight to midnight, as a window of time. */
export const dayWindow = (day: Date): [number, number] => [
  new Date(day.getFullYear(), day.getMonth(), day.getDate()).getTime(),
  new Date(day.getFullYear(), day.getMonth(), day.getDate() + 1).getTime(),
];

/** Everyone `meetings` name, guests and organizers: the Calendar reads them as one people read
 * (CalendarPage), and the window reads it ahead with the month (app/page-reads.ts). */
export const namedIn = (meetings: readonly Meeting[]): string[] =>
  meetings.flatMap((m) => (m.organizer ? [...m.attendees, m.organizer] : m.attendees));
