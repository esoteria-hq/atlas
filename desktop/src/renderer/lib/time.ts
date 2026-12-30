// Times as Atlas says them (old Atlas apps/desktop/src/renderer/paper/format.ts).
import { clockAt } from "../../shared/clock-words";
import { clockIn, dayOf, dayStart, knownZone, minutesOn, wallText, type Zone } from "./day-clock";

export { clockIn };

/** "10:31 am", "10 am": the app's one way to say a time of day (`shared/clock-words.ts`). */
export const clockOf = clockAt;

/** The day `at` falls on as YYYY-MM-DD on the clock of `zone`, else this computer's. */
export const dayKeyIn = (at: number | Date, zone: Zone): string =>
  wallText(Number(at), zone).slice(0, 10);

/** The hour (0 to 23) `at` falls in on the clock of `zone`, else this computer's. */
export const hourIn = (at: number | Date, zone: Zone): number =>
  Math.floor(minutesOn(Number(at), zone) / 60);

/** The weekday (0 is Sunday) `at` falls on, on the clock of `zone`, else this computer's. */
export const weekdayIn = (at: number | Date, zone: Zone): number =>
  dayOf(Number(at), zone).getDay();

/** When the day `at` falls on began, on the clock of `zone`, else this computer's. */
export const dayStartIn = (at: number | Date, zone: Zone): number =>
  dayStart(dayOf(Number(at), zone), zone);

/** When the day `at` falls on ends, on the clock of `zone`, else this computer's. A day is 23 to 25
 * hours long, so half a day past the next midnight is always in the next one. */
export const dayEndIn = (at: number | Date, zone: Zone): number =>
  dayStartIn(dayStartIn(at, zone) + 36 * 60 * 60 * 1000, zone);

/** "today 9:58 am", "yesterday 4:10 pm", "Sep 18", or "Sep 18, 2025" in another year; on the clock
 * of `zone` when given, else this computer's. */
export function whenOf(at: number | Date, now: Date, zone?: Zone): string {
  const days = -daysFrom(Number(at), now.getTime(), zone);
  if (days === 0) return `today ${clockIn(at, zone)}`;
  if (days === 1) return `yesterday ${clockIn(at, zone)}`;
  return `${monthDayOf(at, zone)}${yearBeside(at, now, zone)}`;
}

/** ", 2025" where the day is in another year than `now`. */
function yearBeside(at: number | Date, now: Date, zone: Zone): string {
  const year = dayOf(Number(at), zone).getFullYear();
  return year === dayOf(now.getTime(), zone).getFullYear() ? "" : `, ${year}`;
}

/** `at` as `format` says it on the clock of `zone`, else this computer's. */
export function dateIn(at: number | Date, zone: Zone, format: Intl.DateTimeFormatOptions): string {
  return new Date(at).toLocaleDateString("en-US", { ...format, timeZone: knownZone(zone) });
}

/** "Tue", on the clock of `zone` when given, else this computer's. */
export const weekdayOf = (at: number | Date, zone?: Zone): string =>
  dateIn(at, zone, { weekday: "short" });

/** "Sep 18", on the clock of `zone` when given, else this computer's. */
export const monthDayOf = (at: number | Date, zone?: Zone): string =>
  dateIn(at, zone, { month: "short", day: "numeric" });

/** When something comes next: "today 6 am", "tomorrow 3:20 am", "Mon 7 am", "Oct 1, 9 am",
 * on the clock of `zone` when given, else this computer's. */
export function nextWhenOf(at: number | Date, now: Date, zone?: Zone): string {
  const date = new Date(at);
  const ahead = daysFrom(date.getTime(), now.getTime(), zone);
  const clock = clockIn(date, zone);
  if (ahead <= 0) return `today ${clock}`;
  if (ahead === 1) return `tomorrow ${clock}`;
  if (ahead < 7) return `${weekdayOf(date, zone)} ${clock}`;
  return `${monthDayOf(date, zone)}, ${clock}`;
}

/** When something happened, with its time on any day: "today 9:58 am", "yesterday 4:10 pm",
 * "Tue 9:05 am" within the week, "Oct 2, 9:05 am" before it, "Dec 30, 2025, 9:05 am" in another
 * year. */
export function pastWhenOf(at: number | Date, now: Date, zone?: Zone): string {
  const ago = -daysFrom(Number(at), now.getTime(), zone);
  const clock = clockIn(at, zone);
  if (ago <= 0) return `today ${clock}`;
  if (ago === 1) return `yesterday ${clock}`;
  if (ago < 7) return `${weekdayOf(at, zone)} ${clock}`;
  return `${monthDayOf(at, zone)}${yearBeside(at, now, zone)}, ${clock}`;
}

/** Whole days from `now`'s day to `t`'s: 0 today, 1 tomorrow, -1 yesterday; days on the clock of
 * `zone` when given, else this computer's. */
export function daysFrom(t: number, now: number, zone?: Zone): number {
  return Math.round((dayOf(t, zone).getTime() - dayOf(now, zone).getTime()) / 86_400_000);
}

/** A day as YYYY-MM-DD on this computer's clock. */
export function dayKeyOf(at: number | Date): string {
  const date = new Date(at);
  const two = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${two(date.getMonth() + 1)}-${two(date.getDate())}`;
}

/** "November 9, 2026". */
export function fullDateOf(at: number | Date): string {
  return new Date(at).toLocaleDateString("en-US", {
    month: "long",
    day: "numeric",
    year: "numeric",
  });
}

/** "Mon Sep 28". */
export function weekdayDateOf(at: number | Date): string {
  return new Date(at)
    .toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" })
    .replace(",", "");
}

/** A day's word as a sentence says it: "today", "tomorrow" and "yesterday" lowercase, any other
 * as it is ("Was due yesterday", "Was due Mon Sep 28"). */
export const inSentence = (day: string): string =>
  /^(Today|Tomorrow|Yesterday)$/.test(day) ? day.toLowerCase() : day;

/** A day (YYYY-MM-DD) beside `today`: "Tomorrow", "Yesterday", else "Mon Sep 28". */
export function dayLabelOf(day: string, today: string): string {
  const [y, m, d] = today.split("-").map(Number);
  const near = (offset: number) => dayKeyOf(new Date(y ?? 0, (m ?? 1) - 1, (d ?? 1) + offset));
  if (day === near(1)) return "Tomorrow";
  if (day === near(-1)) return "Yesterday";
  const [dy, dm, dd] = day.split("-").map(Number);
  return weekdayDateOf(new Date(dy ?? 0, (dm ?? 1) - 1, dd ?? 1));
}

/** "6:02 am" today, "Yesterday", else "Mon Sep 28": a clock only today, so a list never mixes
 * "Yesterday 6:05 am" with "Sun Sep 27". */
export function shortWhenOf(at: number | Date, now: Date, zone?: Zone): string {
  const ago = -daysFrom(Number(at), now.getTime(), zone);
  if (ago === 0) return clockIn(at, zone);
  return ago === 1 ? "Yesterday" : weekdayDateOf(dayOf(Number(at), zone));
}

/** "5 minutes ago" or "2 hours ago" within a day of `now`, else as `whenOf` says it. */
export function agoOf(at: number | Date, now: Date, zone?: Zone): string {
  const minutes = Math.floor((now.getTime() - new Date(at).getTime()) / 60_000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} minute${minutes === 1 ? "" : "s"} ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} hour${hours === 1 ? "" : "s"} ago`;
  return whenOf(at, now, zone);
}
