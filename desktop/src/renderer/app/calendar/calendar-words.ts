// A calendar in words and days: the month's cells, a day's meetings, today's next call and Join.
import { clockAt, spanWords } from "../../../shared/clock-words";
import type { CalendarMeeting } from "../../api/meetings";
import { dayKeyOf, daysFrom, weekdayDateOf } from "../../lib/time";

export { daysFrom };

const JOIN_EARLY_MS = 15 * 60_000;

/** An all-day event is on its dates wherever the user is: its start and end are the midnights of
 * their own clock, never the engine's UTC ones, which fall on the day before in America. */
const midnightOf = (day: string): number => new Date(`${day}T00:00:00`).getTime();
export const startOf = (m: CalendarMeeting) =>
  m.allDay ? midnightOf(m.allDay.from) : Date.parse(m.start);
export const endOf = (m: CalendarMeeting) =>
  m.allDay ? midnightOf(m.allDay.to) : Date.parse(m.end);
export const isAllDay = (m: CalendarMeeting) =>
  !!m.allDay || endOf(m) - startOf(m) >= 23 * 3_600_000;
export const isOver = (m: CalendarMeeting, now: number) => now >= endOf(m);
export const isOn = (m: CalendarMeeting, now: number) =>
  !isAllDay(m) && now >= startOf(m) && now < endOf(m);

/** A time as every screen says it: "4 pm", "2:30 pm". */
export const timeOfDay = (t: number): string => clockAt(t);

/** A line of a transcript's time, down the side of a column of them: "3:01". */
export function timeStamp(t: number): string {
  const d = new Date(t);
  return `${d.getHours() % 12 || 12}:${String(d.getMinutes()).padStart(2, "0")}`;
}

/** "4 to 4:30 pm", "11:30 am to 1 pm": the half of the day once when both ends share it. */
export const timeSpan = spanWords;

/** How long it runs, in the fewest words: "30 min", "1 hr", "1 hr 15 min". */
export function lengthOf(m: CalendarMeeting): string {
  const minutes = Math.max(1, Math.round((endOf(m) - startOf(m)) / 60_000));
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return [hours && `${hours} hr`, rest && `${rest} min`].filter(Boolean).join(" ");
}
export const timeOf = (m: CalendarMeeting) => (isAllDay(m) ? "All day" : timeOfDay(startOf(m)));

export function awayWord(n: number): string {
  if (n === 0) return "Today";
  if (n === 1) return "Tomorrow";
  if (n === -1) return "Yesterday";
  return n < 0 ? `${-n} days ago` : `In ${n} days`;
}

export function dayName(t: number, now: number): string {
  const n = daysFrom(t, now);
  return n === 0 ? "Today" : n === 1 ? "Tomorrow" : n === -1 ? "Yesterday" : weekdayDateOf(t);
}

export const monthName = (y: number, mo: number, form: "long" | "short" = "long") =>
  new Date(y, mo, 1).toLocaleDateString("en-US", { month: form });

export const meetingName = (m: CalendarMeeting) =>
  m.title.trim() || m.attendees.find((a) => a.trim())?.trim() || "Meeting";

/** Monday first, only the weeks the month has: its day numbers, 0 for a cell outside it. */
export function monthCells(y: number, mo: number): number[] {
  const lead = (new Date(y, mo, 1).getDay() + 6) % 7;
  const length = new Date(y, mo + 1, 0).getDate();
  const cells = [...Array<number>(lead).fill(0), ...Array.from({ length }, (_, i) => i + 1)];
  while (cells.length % 7) cells.push(0);
  return cells;
}

export const monthWindow = (y: number, mo: number): [number, number] => [
  new Date(y, mo, 1).getTime(),
  new Date(y, mo + 1, 1).getTime(),
];

export function onDay(
  list: readonly CalendarMeeting[],
  y: number,
  mo: number,
  d: number,
): CalendarMeeting[] {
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

/** What comes after a day: the meetings that start later and aren't over, soonest first. */
export function comingAfter(
  list: readonly CalendarMeeting[],
  day: Date,
  now: number,
): CalendarMeeting[] {
  const [, from] = dayWindow(day);
  return list
    .filter((m) => startOf(m) >= from && !isOver(m, now))
    .sort((a, b) => startOf(a) - startOf(b) || endOf(a) - endOf(b));
}

export function nextToday(list: readonly CalendarMeeting[], now: number): CalendarMeeting | null {
  const d = new Date(now);
  const carried = list.filter((m) => isOn(m, now) && daysFrom(startOf(m), now) < 0);
  const open = [...carried, ...onDay(list, d.getFullYear(), d.getMonth(), d.getDate())].filter(
    (m) => !isAllDay(m) && !isOver(m, now),
  );
  return open.find((m) => !!m.joinUrl || m.attendees.length > 0) ?? open[0] ?? null;
}

export function whenWord(m: CalendarMeeting, now: number, live = false): string {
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

export const joinable = (m: CalendarMeeting, now: number, next: CalendarMeeting | null) =>
  webLink(m.joinUrl) &&
  (daysFrom(startOf(m), now) === 0 || isOn(m, now)) &&
  !isOver(m, now) &&
  (m.id === next?.id || isOn(m, now) || startOf(m) - now <= JOIN_EARLY_MS);

export const dayWindow = (day: Date): [number, number] => [
  new Date(day.getFullYear(), day.getMonth(), day.getDate()).getTime(),
  new Date(day.getFullYear(), day.getMonth(), day.getDate() + 1).getTime(),
];

export const namedIn = (meetings: readonly CalendarMeeting[]): string[] =>
  meetings.flatMap((m) => (m.organizer ? [...m.attendees, m.organizer] : m.attendees));
