// When a routine runs, as marks to draw: which days of the week or month, and where in the day.
import type { RoutineTrigger } from "../../../contract/generated";
import { minutesOf, timeTyped } from "../../lib/time-typed";

export type Rhythm =
  /** Days of the week (0 is Sunday), each running at `at`, in shares of a day from midnight. */
  | { kind: "week"; days: readonly number[]; at: readonly number[] }
  | { kind: "month"; days: readonly number[] }
  | { kind: "once"; at: number }
  | { kind: "event"; source: string }
  | { kind: "meeting"; side: "before" | "after" };

const NAMED = ["SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT"];

/** One field of a five-field schedule as the numbers it names; null for one that isn't read. */
function numbersIn(field: string, from: number, to: number): number[] | null {
  const found = new Set<number>();
  for (const part of field.split(",")) {
    const read = /^(\*|[A-Z]{3}|\d+)(?:-([A-Z]{3}|\d+))?(?:\/(\d+))?$/.exec(part);
    if (!read) return null;
    const [, first = "", last, every] = read;
    const step = every === undefined ? 1 : Number(every);
    const numberOf = (word: string) => (/^\d+$/.test(word) ? Number(word) : NAMED.indexOf(word));
    const lo = first === "*" ? from : numberOf(first);
    const hi = first === "*" || (every !== undefined && !last) ? to : last ? numberOf(last) : lo;
    if (step < 1 || lo < from || hi > to || lo > hi) return null;
    for (let n = lo; n <= hi; n += step) found.add(n);
  }
  return [...found].sort((a, b) => a - b);
}

/** A schedule as its days, of the week (0 is Sunday) or of the month, and its minutes past
 * midnight; null for one no single picture says. */
export interface Timetable {
  readonly days: readonly number[] | null;
  readonly dates: readonly number[] | null;
  readonly at: readonly number[];
}

export function timetableOf(cron: string): Timetable | null {
  const fields = cron.trim().toUpperCase().split(/\s+/);
  if (fields.length !== 5) return null;
  const [minute = "", hour = "", dayOfMonth = "", month = "", dayOfWeek = ""] = fields;
  const minutes = numbersIn(minute, 0, 59);
  const hours = numbersIn(hour, 0, 23);
  const week = numbersIn(dayOfWeek, 0, 7);
  const dates = numbersIn(dayOfMonth, 1, 31);
  if (!minutes || !hours || !week || !dates || month !== "*") return null;
  const monthly = dayOfMonth !== "*";
  if (monthly && dayOfWeek !== "*") return null;
  return {
    days: monthly ? null : [...new Set(week.map((day) => day % 7))],
    dates: monthly ? dates : null,
    at: hours.flatMap((h) => minutes.map((m) => h * 60 + m)),
  };
}

export function cronRhythm(cron: string): Rhythm | null {
  const table = timetableOf(cron);
  if (!table) return null;
  if (table.dates) return { kind: "month", days: table.dates };
  return { kind: "week", days: table.days ?? [], at: table.at.map((m) => m / 1440) };
}

export function rhythmOf(trigger: RoutineTrigger | null | undefined): Rhythm | null {
  if (!trigger) return null;
  if (trigger.kind === "schedule") return cronRhythm(trigger.cron);
  if (trigger.kind === "once") return { kind: "once", at: trigger.at * 1000 };
  if (trigger.kind === "github") return { kind: "event", source: "github" };
  return { kind: "event", source: trigger.source };
}

const EVERY =
  /^every (day|morning|weekday|(?:sun|mon|tues|wednes|thurs|fri|satur)day)(?: at (\d{1,2})(?::(\d{2}))? ?(am|pm)?)?\b/i;

const EVERY_FEW = /^every (\d{1,2}) min(?:utes)?, (\d{1,2} ?[ap]m) to (\d{1,2} ?[ap]m)$/i;

/** The schedule some words open with ("Every day at 6 am"); null when they name no time. An hour
 * with no half is the one people mean of a working day, as a time field reads it. */
export function saidCron(words: string): string | null {
  const [, few, from = "", to = ""] = EVERY_FEW.exec(words.trim()) ?? [];
  const [first, last] = [timeTyped(from), timeTyped(to)];
  if (few && first && last && minutesOf(first) < minutesOf(last))
    return `*/${few} ${minutesOf(first) / 60}-${minutesOf(last) / 60 - 1} * * *`;
  const [, day = "", hour, minute = "0", half = ""] = EVERY.exec(words.trim()) ?? [];
  if (!day || !hour) return null;
  const time = timeTyped(`${hour}:${minute.padStart(2, "0")} ${half}`);
  if (!time) return null;
  const at = minutesOf(time);
  const named = NAMED.indexOf(day.slice(0, 3).toUpperCase());
  const days = /^weekday$/i.test(day) ? "1-5" : named >= 0 ? String(named) : "*";
  return `${at % 60} ${Math.floor(at / 60)} * * ${days}`;
}

/** The rhythm of a routine whose schedule comes only in the engine's words, as a built-in's
 * does. */
export function saidRhythm(cadence: string): Rhythm | null {
  const cron = saidCron(cadence);
  if (cron) return cronRhythm(cron);
  const [, side] = /^(before|after) (?:each |every )?meetings?$/i.exec(cadence.trim()) ?? [];
  return side ? { kind: "meeting", side: /before/i.test(side) ? "before" : "after" } : null;
}
