// Times as Atlas says them (old Atlas apps/desktop/src/renderer/paper/format.ts).

/** "10:31 am". */
export function clockOf(at: number | Date): string {
  const date = new Date(at);
  const hour = date.getHours();
  const minutes = String(date.getMinutes()).padStart(2, "0");
  return `${hour % 12 || 12}:${minutes} ${hour < 12 ? "am" : "pm"}`;
}

/** `format`'s parts of `at` on the clock of `zone` (an IANA name); null when the zone is one this
 * computer doesn't know. */
function partsIn(
  at: number | Date,
  zone: string,
  format: Intl.DateTimeFormatOptions,
): Record<string, string> | null {
  try {
    const parts = new Intl.DateTimeFormat("en-US", { ...format, timeZone: zone }).formatToParts(
      new Date(at),
    );
    return Object.fromEntries(parts.map((part) => [part.type, part.value]));
  } catch {
    return null;
  }
}

/** "10:31 am" on the clock of `zone`, else this computer's. */
export function clockIn(at: number | Date, zone: string | null | undefined): string {
  const parts = zone && partsIn(at, zone, { hour: "numeric", minute: "2-digit", hour12: true });
  if (!parts) return clockOf(at);
  return `${parts.hour}:${parts.minute} ${(parts.dayPeriod ?? "").toLowerCase()}`;
}

/** The day `at` falls on as YYYY-MM-DD on the clock of `zone`, else this computer's. */
export function dayKeyIn(at: number | Date, zone: string | null | undefined): string {
  const parts = zone && partsIn(at, zone, { year: "numeric", month: "2-digit", day: "2-digit" });
  return parts ? `${parts.year}-${parts.month}-${parts.day}` : dayKeyOf(at);
}

/** The hour (0 to 23) `at` falls in on the clock of `zone`, else this computer's. */
export function hourIn(at: number | Date, zone: string | null | undefined): number {
  const parts = zone && partsIn(at, zone, { hour: "numeric", hourCycle: "h23" });
  return parts ? Number(parts.hour) : new Date(at).getHours();
}

/** The weekday (0 is Sunday) `at` falls on, on the clock of `zone`, else this computer's. */
export const weekdayIn = (at: number | Date, zone: string | null | undefined): number =>
  new Date(`${dayKeyIn(at, zone)}T00:00:00Z`).getUTCDay();

/** When the day `at` falls on began, on the clock of `zone`, else this computer's. */
export function dayStartIn(at: number | Date, zone: string | null | undefined): number {
  const key = dayKeyIn(at, zone);
  const [y = 0, m = 1, d = 1] = key.split("-").map(Number);
  const midnight = Date.UTC(y, m - 1, d);
  const ahead = (t: number) => {
    const p = zone && partsIn(t, zone, WALL);
    if (!p) return null;
    const n = (part: string) => Number(p[part]);
    return Date.UTC(n("year"), n("month") - 1, n("day"), n("hour"), n("minute"), n("second")) - t;
  };
  const guess = ahead(midnight);
  if (guess === null) return new Date(y, m - 1, d).getTime();
  // The offset at UTC midnight may not be the one at the zone's midnight, so read it again there.
  // Where the clocks skip the zone's midnight, that lands on the day before: the day begins when
  // they change, at midnight on the offset before.
  const start = midnight - (ahead(midnight - guess) ?? guess);
  return dayKeyIn(start, zone) === key ? start : midnight - guess;
}

const WALL: Intl.DateTimeFormatOptions = {
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hourCycle: "h23",
};

/** "today 9:58 am", "yesterday 4:10 pm", "Sep 18", or "Sep 18, 2025" in another year. */
export function whenOf(at: number | Date, now: Date): string {
  const date = new Date(at);
  const day = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const days = Math.round((day(now) - day(date)) / 86_400_000);
  if (days === 0) return `today ${clockOf(date)}`;
  if (days === 1) return `yesterday ${clockOf(date)}`;
  const sameYear = date.getFullYear() === now.getFullYear();
  return date.toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    ...(sameYear ? {} : { year: "numeric" }),
  });
}

/** `at` as `format` says it on the clock of `zone`, else this computer's. */
export function dateIn(
  at: number | Date,
  zone: string | null | undefined,
  format: Intl.DateTimeFormatOptions,
): string {
  const known = zone && partsIn(at, zone, format) ? zone : undefined;
  return new Date(at).toLocaleDateString("en-US", { ...format, timeZone: known });
}

/** "Tue", on the clock of `zone` when given, else this computer's. */
export const weekdayOf = (at: number | Date, zone?: string | null): string =>
  dateIn(at, zone, { weekday: "short" });

/** "Sep 18", on the clock of `zone` when given, else this computer's. */
export const monthDayOf = (at: number | Date, zone?: string | null): string =>
  dateIn(at, zone, { month: "short", day: "numeric" });

/** When something comes next: "today 6:00 am", "tomorrow 3:20 am", "Mon 7:00 am", "Oct 1, 9:00 am",
 * on the clock of `zone` when given, else this computer's. */
export function nextWhenOf(at: number | Date, now: Date, zone?: string | null): string {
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
export function pastWhenOf(at: number | Date, now: Date): string {
  const date = new Date(at);
  const ago = -daysFrom(date.getTime(), now.getTime());
  if (ago <= 0) return `today ${clockOf(date)}`;
  if (ago === 1) return `yesterday ${clockOf(date)}`;
  if (ago < 7) return `${weekdayOf(date)} ${clockOf(date)}`;
  const year = date.getFullYear() === now.getFullYear() ? "" : `, ${date.getFullYear()}`;
  return `${monthDayOf(date)}${year}, ${clockOf(date)}`;
}

/** Whole days from `now`'s day to `t`'s: 0 today, 1 tomorrow, -1 yesterday; days on the clock of
 * `zone` when given, else this computer's. */
export function daysFrom(t: number, now: number, zone?: string | null): number {
  const noon = (at: number) => Date.parse(`${dayKeyIn(at, zone)}T12:00:00Z`);
  return Math.round((noon(t) - noon(now)) / 86_400_000);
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
export function shortWhenOf(at: number | Date, now: Date): string {
  const day = dayKeyOf(at);
  if (day === dayKeyOf(now)) return clockOf(at);
  return dayLabelOf(day, dayKeyOf(now)) === "Yesterday" ? "Yesterday" : weekdayDateOf(at);
}

/** "5 minutes ago" or "2 hours ago" within a day of `now`, else as `whenOf` says it. */
export function agoOf(at: number | Date, now: Date): string {
  const minutes = Math.floor((now.getTime() - new Date(at).getTime()) / 60_000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} minute${minutes === 1 ? "" : "s"} ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} hour${hours === 1 ? "" : "s"} ago`;
  return whenOf(at, now);
}
