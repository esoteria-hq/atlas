// The days a shelf or a list is in, and when a thing on it was made, all on the user's own clock:
// a day's leaf and its name, and its time in as few words as its place needs.
import { agoOf, clockIn, dateIn, dayKeyIn, daysFrom } from "./time";

export interface DayNamed {
  /** "Today", "Yesterday", "Wednesday" within the week, "Nov 6" before it. */
  readonly label: string;
  /** What its leaf says: "6" under "Nov". */
  readonly leaf: { readonly day: string; readonly over: string };
}

const WEEK = 6;
const noonOf = (key: string) => Date.parse(`${key}T12:00:00Z`);
const say = (key: string, format: Intl.DateTimeFormatOptions) => dateIn(noonOf(key), "UTC", format);

/** A day (YYYY-MM-DD) as the user names it on `today`. */
export function dayNamed(key: string, today: string): DayNamed {
  const ago = Math.round((noonOf(today) - noonOf(key)) / 86_400_000);
  const year = key.slice(0, 4) === today.slice(0, 4) ? {} : ({ year: "numeric" } as const);
  const label =
    ago === 0
      ? "Today"
      : ago === 1
        ? "Yesterday"
        : ago === -1
          ? "Tomorrow"
          : ago > 0 && ago <= WEEK
            ? say(key, { weekday: "long" })
            : say(key, { month: "short", day: "numeric", ...year });
  return {
    label,
    leaf: { day: String(Number(key.slice(8))), over: say(key, { month: "short" }) },
  };
}

/** Whether `at` is within the week, so its day has a name. */
export const inWeek = (at: number, now: number, zone: string | undefined): boolean =>
  -daysFrom(at, now, zone) <= WEEK;

/** "November", "December 2025": the month a day long gone is in. */
export function monthNamed(key: string, today: string): string {
  const year = key.slice(0, 4) === today.slice(0, 4) ? {} : ({ year: "numeric" } as const);
  return say(key, { month: "long", ...year });
}

/** "2:30 pm" today, "Yesterday", "Wed" within the week, else "Nov 6". */
export function shortWhenIn(at: number, now: number, zone: string | undefined): string {
  const key = dayKeyIn(at, zone);
  const today = dayKeyIn(now, zone);
  if (key === today) return clockIn(at, zone);
  const { label } = dayNamed(key, today);
  return label === "Yesterday" || !inWeek(at, now, zone) ? label : say(key, { weekday: "short" });
}

/** "2 hours ago" within a day, "yesterday 4:10 pm", "Wed 9 am" within the week, else "Nov 6". */
export function agoIn(at: number, now: number, zone: string | undefined): string {
  if (now - at < 86_400_000) return agoOf(at, new Date(now));
  return pastWhenIn(at, now, zone, false);
}

/** "today 9:58 am", "yesterday 4:10 pm", "Wed 9:05 am" within the week, "Nov 6, 9:05 am". */
export function pastWhenIn(
  at: number,
  now: number,
  zone: string | undefined,
  timed = true,
): string {
  const clock = clockIn(at, zone);
  const ago = -daysFrom(at, now, zone);
  if (ago <= 0) return `today ${clock}`;
  if (ago === 1) return `yesterday ${clock}`;
  const key = dayKeyIn(at, zone);
  if (ago <= WEEK) return `${say(key, { weekday: "short" })} ${clock}`;
  const { label } = dayNamed(key, dayKeyIn(now, zone));
  return timed ? `${label}, ${clock}` : label;
}

/** "Also today", "Also yesterday", "Also on Wednesday": over what else a day held. */
export function alsoOn(at: number, now: number, zone: string | undefined): string {
  const { label } = dayNamed(dayKeyIn(at, zone), dayKeyIn(now, zone));
  return /^(Today|Yesterday)$/.test(label) ? `Also ${label.toLowerCase()}` : `Also on ${label}`;
}
