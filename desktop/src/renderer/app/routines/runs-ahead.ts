// The days the week strip shows and every run that stands on them: what ran, from the runs
// themselves, and what is to come, from each routine's schedule. Moving a run is here too: the
// schedule that a run pulled to another time or day leaves behind.
import type { RoutineTrigger } from "../../../contract/generated";
import { ENDED_WORDS, type Routine, type Run } from "../../api/routines";
import type { IconName } from "../../components/icon";
import type { Light } from "../../lib/lights";
import { dayKeyIn, dayStartIn, hourIn } from "../../lib/time";
import { type Timetable, saidCron, timetableOf } from "./rhythm";
import { runsOf } from "./routine-words";

const DAY_MS = 86_400_000;
const MINUTE_MS = 60_000;
/** The strip's days before today and after it. */
export const BACK = 7;
const AHEAD = 9;
/** Runs of one routine closer than this stand as one, the latest of them. */
const TOGETHER_MS = 2 * 3_600_000;
/** More runs in a day than this are drawn as a stretch of it. */
const MARKS_MOST = 4;

export interface Day {
  readonly start: number;
  readonly end: number;
  readonly weekday: number;
  readonly date: number;
}

const kept = new Map<string, readonly Day[]>();

/** The strip's days on the clock of `zone`, read once a day: a run being pulled asks each frame. */
export function daysAround(now: number, zone: string | null | undefined): readonly Day[] {
  const today = dayKeyIn(now, zone);
  const key = `${zone ?? ""} ${today}`;
  const had = kept.get(key);
  if (had) return had;
  // Noon is the same day whichever way the clocks change.
  const noon = Date.parse(`${today}T12:00:00Z`);
  const middle = dayStartIn(now, zone) + DAY_MS / 2;
  const starts = Array.from({ length: BACK + AHEAD + 2 }, (_, i) =>
    dayStartIn(middle + (i - BACK) * DAY_MS, zone),
  );
  const days = starts.slice(0, -1).map((start, i) => {
    const on = new Date(noon + (i - BACK) * DAY_MS);
    return {
      start,
      end: starts[i + 1] ?? start + DAY_MS,
      weekday: on.getUTCDay(),
      date: on.getUTCDate(),
    };
  });
  if (kept.size > 12) kept.clear();
  kept.set(key, days);
  return days;
}

const plain = (day: Day) => day.end - day.start === DAY_MS;

/** `minute` past midnight on `day`, right on the days the clocks change too. */
export function momentOn(day: Day, minute: number, zone: string | null | undefined): number {
  const at = day.start + minute * MINUTE_MS;
  if (plain(day)) return at;
  const off = Math.floor(minute / 60) - hourIn(at, zone);
  return Math.abs(off) > 2 ? at : at + off * 60 * MINUTE_MS;
}

/** The day `at` is on and its minutes past midnight there; null off the strip. */
export function placeOf(
  at: number,
  days: readonly Day[],
  zone: string | null | undefined,
): { index: number; minute: number } | null {
  const index = days.findIndex((day) => at >= day.start && at < day.end);
  const day = days[index];
  if (!day) return null;
  const run = Math.floor((at - day.start) / MINUTE_MS);
  return { index, minute: plain(day) ? run : hourIn(at, zone) * 60 + (run % 60) };
}

const dayStartOf = (at: number, days: readonly Day[]) =>
  days.find((day) => at >= day.start && at < day.end)?.start ?? at;

/** Which of its day's runs the `i`th is, for all but the first. */
function sameDay(all: readonly Stand[], i: number, days: readonly Day[]): string {
  const start = dayStartOf(all[i]?.at ?? 0, days);
  const n = all.slice(0, i).filter((one) => dayStartOf(one.at, days) === start).length;
  return n ? ` ${n}` : "";
}

/** What a routine keeps time by: its schedule and the clock it is on, or its one moment. */
export type Clock =
  | { readonly kind: "cron"; readonly cron: string; readonly zone: string | null | undefined }
  | { readonly kind: "once"; readonly at: number };

export function clockOf(r: Routine, own: string | null | undefined): Clock | null {
  const trigger = r.schedule?.trigger;
  if (trigger?.kind === "schedule")
    return {
      kind: "cron",
      cron: trigger.cron,
      zone: r.schedule?.timezone ?? trigger.timezone ?? own,
    };
  if (trigger?.kind === "once") return { kind: "once", at: trigger.at * 1000 };
  const cron = trigger ? null : saidCron(r.cadence);
  return cron ? { kind: "cron", cron, zone: own } : null;
}

const runsOn = (day: Day, table: Timetable) =>
  table.dates ? table.dates.includes(day.date) : !!table.days?.includes(day.weekday);

interface Stand {
  readonly at: number;
  /** The end of a stretch of runs too many to tell apart. */
  readonly to?: number;
}

/** When `clock` strikes from `now` to the strip's end. */
export function strikes(clock: Clock, now: number, until = Number.POSITIVE_INFINITY): Stand[] {
  if (clock.kind === "once") return clock.at > now && clock.at <= until ? [{ at: clock.at }] : [];
  const table = timetableOf(clock.cron);
  if (!table) return [];
  const days = daysAround(now, clock.zone);
  return days.slice(BACK).flatMap((day): Stand[] => {
    if (!runsOn(day, table)) return [];
    const times = table.at
      .map((minute) => momentOn(day, minute, clock.zone))
      .filter((at) => at > now && at <= until);
    const [first, last] = [times[0], times.at(-1)];
    if (first === undefined || last === undefined) return [];
    return table.at.length > MARKS_MOST && last > first
      ? [{ at: first, to: last }]
      : times.map((at) => ({ at }));
  });
}

type RunKind = "ahead" | "ran" | "failed" | "skipped" | "waiting" | "running" | "ghost";

/** One run on the strip, or a stretch of them. */
export interface Stood extends Stand {
  readonly key: string;
  /** The routine whose run it is. */
  readonly of: string;
  readonly name: string;
  readonly icon: IconName;
  readonly light: Light;
  readonly kind: RunKind;
  readonly run?: Run;
  readonly count?: number;
}

const KINDS: Readonly<Record<Run["status"], RunKind>> = {
  ran: "ran",
  stopped: "skipped",
  skipped: "skipped",
  failed: "failed",
  waiting: "waiting",
  ready: "running",
  running: "running",
};

export interface Looks {
  readonly icon: IconName;
  readonly light: Light;
}

/** Everything of `r` that stands on the strip; `pulled` is the schedule it is being moved to. */
export function standsOf(
  r: Routine,
  looks: Looks,
  now: number,
  zone: string | null | undefined,
  pulled?: Clock | null,
): Stood[] {
  const base = { of: r.id, name: r.name, ...looks };
  const days = daysAround(now, zone);
  const stood = ({ run, at, count }: { run: Run; at: number; count: number }): Stood => ({
    ...base,
    key: `${r.id} was ${run.at}`,
    at,
    kind: KINDS[run.status],
    run,
    ...(count > 1 ? { count } : {}),
  });
  const past = days.flatMap((day, i): Stood[] => {
    const here = runsOf(r).filter((run) => {
      const at = new Date(run.at).getTime();
      return at >= day.start && at < day.end;
    });
    const sorted = here
      .map((run) => ({ run, at: new Date(run.at).getTime() }))
      .sort((a, b) => a.at - b.at);
    const groups: { run: Run; at: number; count: number }[] = [];
    for (const one of sorted) {
      const last = groups.at(-1);
      if (last && one.at - last.at < TOGETHER_MS)
        groups[groups.length - 1] = { ...one, count: last.count + 1 };
      else groups.push({ ...one, count: 1 });
    }
    const [first, last] = [sorted[0], sorted.at(-1)];
    // All day long it is a stretch; a few times over an hour or two it is one mark.
    if (here.length > MARKS_MOST && first && last && last.at - first.at > TOGETHER_MS)
      return [
        {
          ...base,
          key: `${r.id} was ${i}`,
          at: first.at,
          to: last.at,
          kind: "ran",
          count: here.length,
        },
      ];
    return groups.map(stood);
  });
  if (!r.on || r.stuck) return past;
  const clock = pulled ?? clockOf(r, zone);
  const ends = r.schedule?.endsAt == null ? undefined : r.schedule.endsAt * 1000;
  const ahead = clock ? strikes(clock, now, ends) : [];
  const next = r.next ? new Date(r.next).getTime() : Number.NaN;
  // A schedule only the engine can read still has its next run.
  const all = ahead.length || clock || !(next > now) ? ahead : [{ at: next }];
  return [
    ...past,
    ...all.map((one, i) => ({
      ...base,
      ...one,
      // By its day, so a day that comes or goes as it is pulled moves none of the others.
      key: `${r.id} on ${dayStartOf(one.at, days)}${sameDay(all, i, days)}`,
      kind: "ahead" as const,
    })),
  ];
}

/** Whether pulling one of its runs can change when it runs: one of the user's own, on, that runs
 * once a day at most, whose instruction Atlas gave us to save again unchanged. */
export function isMovable(r: Routine): boolean {
  if (r.builtIn || !r.on || r.stuck || r.schedule?.ended || !r.editing?.instruction) return false;
  const trigger = r.schedule?.trigger;
  if (trigger?.kind === "once") return true;
  if (trigger?.kind !== "schedule") return false;
  return timetableOf(trigger.cron)?.at.length === 1;
}

export const isEnded = (r: Routine) => (r.schedule?.ended ? ENDED_WORDS[r.schedule.ended] : null);

/** Days as a schedule's fifth field, as the engine's own templates write them. */
function daysField(days: readonly number[]): string {
  const all = [...new Set(days)].sort((a, b) => a - b);
  if (all.length === 7) return "*";
  if (all.join() === "1,2,3,4,5") return "1-5";
  return all.join(",");
}

/** `cron` at another time, on other days when given: null when it can't be said that way. */
export function cronAt(cron: string, minute: number, days?: readonly number[]): string | null {
  const table = timetableOf(cron);
  if (!table || table.at.length !== 1 || days?.length === 0) return null;
  const on = days && table.days ? daysField(days) : (cron.trim().split(/\s+/)[4] ?? "*");
  return `${minute % 60} ${Math.floor(minute / 60)} ${table.dates?.join(",") ?? "*"} * ${on}`;
}

/** The schedule left by pulling the run at `from` to `to`. Its time changes for every day it runs;
 * its day changes for that day alone, and stays when the routine already runs on the other. */
export function pulledClock(clock: Clock, from: number, to: number, now: number): Clock {
  if (clock.kind === "once") return { kind: "once", at: to };
  const days = daysAround(now, clock.zone);
  const [was, will] = [placeOf(from, days, clock.zone), placeOf(to, days, clock.zone)];
  const table = timetableOf(clock.cron);
  const [old, day] = [was && days[was.index], will && days[will.index]];
  if (!table || !will || !old || !day) return clock;
  const week = table.days;
  const moves = week && !week.includes(day.weekday);
  const next = moves
    ? [...week.filter((one) => one !== old.weekday), day.weekday]
    : (week ?? undefined);
  const cron = cronAt(clock.cron, will.minute, next);
  return cron ? { ...clock, cron } : clock;
}

/** `trigger` keeping time by `clock`, everything else about it as it was. */
export function triggerAt(trigger: RoutineTrigger, clock: Clock): RoutineTrigger | null {
  if (trigger.kind === "schedule" && clock.kind === "cron") return { ...trigger, cron: clock.cron };
  if (trigger.kind === "once" && clock.kind === "once")
    return { ...trigger, at: Math.round(clock.at / 1000) };
  return null;
}

/** The day (YYYY-MM-DD) and minutes past midnight of `at` on the clock of `zone`. */
export function placeIn(at: number, zone: string | null | undefined) {
  return {
    day: dayKeyIn(at, zone),
    minute: hourIn(at, zone) * 60 + (Math.floor(at / MINUTE_MS) % 60),
  };
}

/** The moment `minute` past midnight on `day` (YYYY-MM-DD), on the clock of `zone`. */
export function onceAt(day: string, minute: number, zone: string | null | undefined): number {
  const noon = Date.parse(`${day}T12:00:00Z`);
  const near = [-1, 0, 1]
    .map((off) => dayStartIn(noon + off * (DAY_MS / 2), zone))
    .find((start) => dayKeyIn(start, zone) === day);
  const start = near ?? dayStartIn(noon, zone);
  const end = dayStartIn(start + 1.5 * DAY_MS, zone);
  return momentOn({ start, end, weekday: 0, date: 0 }, minute, zone);
}
