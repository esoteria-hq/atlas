// A calendar in words and days: the month's cells, a day's meetings, today's next call and Join.
// Every time is on the user's own clock (`lib/day-clock.ts`): their zone comes last.
import type { CalendarMeeting } from "../../api/meetings";
import { dayKeyOf, daysFrom, weekdayDateOf } from "../../lib/time";
import { clockIn, dayOf, dayStart, minutesOn, spanIn, type Zone } from "../../lib/day-clock";

export { daysFrom };

const JOIN_EARLY_MS = 15 * 60_000;

/** An all-day event is on its dates wherever the user is: its start and end are the midnights of
 * their own clock, never the engine's UTC ones, which fall on the day before in America. */
const midnightOf = (day: string, zone?: Zone): number => {
  const [y = 0, mo = 1, d = 1] = day.split("-").map(Number);
  return dayStart(new Date(y, mo - 1, d), zone);
};
export const startOf = (m: CalendarMeeting, zone?: Zone) =>
  m.allDay ? midnightOf(m.allDay.from, zone) : Date.parse(m.start);
export const endOf = (m: CalendarMeeting, zone?: Zone) =>
  m.allDay ? midnightOf(m.allDay.to, zone) : Date.parse(m.end);
export const isAllDay = (m: CalendarMeeting) =>
  !!m.allDay || Date.parse(m.end) - Date.parse(m.start) >= 23 * 3_600_000;
export const isOver = (m: CalendarMeeting, now: number, zone?: Zone) => now >= endOf(m, zone);
export const isOn = (m: CalendarMeeting, now: number) =>
  !isAllDay(m) && now >= Date.parse(m.start) && now < Date.parse(m.end);

/** A time as every screen says it: "4 pm", "2:30 pm". */
export const timeOfDay = clockIn;

/** A line of a transcript's time, down the side of a column of them: "3:01". */
export function timeStamp(t: number, zone?: Zone): string {
  const at = minutesOn(t, zone);
  return `${Math.floor(at / 60) % 12 || 12}:${String(at % 60).padStart(2, "0")}`;
}

/** "4 to 4:30 pm", "11:30 am to 1 pm": the half of the day once when both ends share it. */
export const timeSpan = spanIn;

/** How long it runs, in the fewest words: "30 min", "1 hr", "1 hr 15 min". */
export function lengthOf(m: CalendarMeeting): string {
  const minutes = Math.max(1, Math.round((Date.parse(m.end) - Date.parse(m.start)) / 60_000));
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return [hours && `${hours} hr`, rest && `${rest} min`].filter(Boolean).join(" ");
}
export const timeOf = (m: CalendarMeeting, zone?: Zone) =>
  isAllDay(m) ? "All day" : clockIn(startOf(m, zone), zone);

export function awayWord(n: number): string {
  if (n === 0) return "Today";
  if (n === 1) return "Tomorrow";
  if (n === -1) return "Yesterday";
  return n < 0 ? `${-n} days ago` : `In ${n} days`;
}

const dateSaid = (t: number, zone?: Zone) => weekdayDateOf(dayOf(t, zone));

export function dayName(t: number, now: number, zone?: Zone): string {
  const n = daysFrom(t, now, zone);
  return n === 0 ? "Today" : n === 1 ? "Tomorrow" : n === -1 ? "Yesterday" : dateSaid(t, zone);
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

export const monthWindow = (y: number, mo: number, zone?: Zone): [number, number] => [
  dayStart(new Date(y, mo, 1), zone),
  dayStart(new Date(y, mo + 1, 1), zone),
];

export function onDay(
  list: readonly CalendarMeeting[],
  y: number,
  mo: number,
  d: number,
  zone?: Zone,
): CalendarMeeting[] {
  const [from, to] = dayWindow(new Date(y, mo, d), zone);
  const ymd = dayKeyOf(new Date(y, mo, d));
  return list
    .filter((m) =>
      m.allDay
        ? m.allDay.from <= ymd && ymd < m.allDay.to
        : Date.parse(m.start) >= from && Date.parse(m.start) < to,
    )
    .sort(
      (a, b) =>
        Number(isAllDay(b)) - Number(isAllDay(a)) ||
        startOf(a, zone) - startOf(b, zone) ||
        endOf(a, zone) - endOf(b, zone),
    );
}

/** What comes after a day: the meetings that start later and aren't over, soonest first. */
export function comingAfter(
  list: readonly CalendarMeeting[],
  day: Date,
  now: number,
  zone?: Zone,
): CalendarMeeting[] {
  const [, from] = dayWindow(day, zone);
  return list
    .filter((m) => startOf(m, zone) >= from && !isOver(m, now, zone))
    .sort((a, b) => startOf(a, zone) - startOf(b, zone) || endOf(a, zone) - endOf(b, zone));
}

export function nextToday(
  list: readonly CalendarMeeting[],
  now: number,
  zone?: Zone,
): CalendarMeeting | null {
  const d = dayOf(now, zone);
  const carried = list.filter((m) => isOn(m, now) && daysFrom(startOf(m, zone), now, zone) < 0);
  const todays = onDay(list, d.getFullYear(), d.getMonth(), d.getDate(), zone);
  const open = [...carried, ...todays].filter((m) => !isAllDay(m) && !isOver(m, now, zone));
  return open.find((m) => !!m.joinUrl || m.attendees.length > 0) ?? open[0] ?? null;
}

export function whenWord(m: CalendarMeeting, now: number, live: boolean, zone?: Zone): string {
  const s = startOf(m, zone);
  const n = daysFrom(s, now, zone);
  if (isAllDay(m))
    return n === 0
      ? "all day today"
      : n === 1
        ? "all day tomorrow"
        : `all day ${dateSaid(s, zone)}`;
  if (isOn(m, now) && n < 0) return live ? "on now" : `started at ${clockIn(s, zone)}`;
  if (n === 0) {
    if (isOver(m, now, zone)) return `ended at ${clockIn(endOf(m, zone), zone)}`;
    if (now >= s) return live ? "on now" : `started at ${clockIn(s, zone)}`;
    const mins = Math.max(1, Math.round((s - now) / 60_000));
    return mins <= 60 ? `in ${mins} min` : `at ${clockIn(s, zone)} today`;
  }
  if (n === 1) return `tomorrow at ${clockIn(s, zone)}`;
  if (n === -1) return `yesterday at ${clockIn(s, zone)}`;
  return `on ${dateSaid(s, zone)} at ${clockIn(s, zone)}`;
}

export const webLink = (url: string | null | undefined): url is string =>
  !!url && /^https?:\/\//i.test(url);

export const joinable = (
  m: CalendarMeeting,
  now: number,
  next: CalendarMeeting | null,
  zone?: Zone,
) =>
  webLink(m.joinUrl) &&
  (daysFrom(startOf(m, zone), now, zone) === 0 || isOn(m, now)) &&
  !isOver(m, now, zone) &&
  (m.id === next?.id || isOn(m, now) || startOf(m, zone) - now <= JOIN_EARLY_MS);

export const dayWindow = (day: Date, zone?: Zone): [number, number] => [
  dayStart(day, zone),
  dayStart(new Date(day.getFullYear(), day.getMonth(), day.getDate() + 1), zone),
];

export const namedIn = (meetings: readonly CalendarMeeting[]): string[] =>
  meetings.flatMap((m) => (m.organizer ? [...m.attendees, m.organizer] : m.attendees));
