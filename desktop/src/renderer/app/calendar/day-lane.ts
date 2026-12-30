// The Calendar's days laid end to end: where each day, hour and meeting stands along the lane, in
// pixels, and the time any place on it is. A night takes a gap, not its hours.
import type { CalendarMeeting } from "../../api/meetings";
import { dayWindow, endOf, isAllDay, onDay, startOf } from "./calendar-words";
import { instantOf, type Zone } from "../../lib/day-clock";
import { hourOn } from "./day-ribbon";

export const HOUR_PX = 160;
export const NIGHT_PX = 40;
/** The least a meeting's leaf is wide: its name still reads. Its bar says how long it lasts. */
export const LEAF_PX = 212;
export const OPEN_PX = 360;
const LEAF_GAP = 8;
/** The hours a day is drawn from and to, unless something on it is earlier or later. */
const FROM = 8;
const TO = 20;
const NOW_ROOM_MS = 45 * 60_000;

export interface Leaf {
  m: CalendarMeeting;
  /** From the day's start. */
  left: number;
  width: number;
  /** The part of its width it really lasts, from its left. */
  lasts: number;
  row: number;
}

export interface DayPlan {
  date: Date;
  /** Names it: the same whatever the zone. */
  key: number;
  /** When it begins and ends. */
  start: number;
  end: number;
  x: number;
  width: number;
  from: number;
  to: number;
  leaves: Leaf[];
  rows: number;
  allDay: CalendarMeeting[];
}

function planDay(
  date: Date,
  list: readonly CalendarMeeting[],
  now: number,
  x: number,
  night: { early: boolean; late: boolean },
  zone: Zone,
): DayPlan {
  const [start, end] = dayWindow(date, zone);
  const timed = list.filter((m) => !isAllDay(m));
  const starts = timed.map((m) => hourOn(date, startOf(m, zone), zone));
  const ends = timed.map((m, i) =>
    Math.max(hourOn(date, endOf(m, zone), zone), (starts[i] ?? 0) + LEAF_PX / HOUR_PX),
  );
  const today = now >= start && now < end;
  const open = today ? [hourOn(date, now - NOW_ROOM_MS, zone)] : [];
  const shut = today ? [hourOn(date, now + NOW_ROOM_MS, zone)] : [];
  const from = night.early ? 0 : Math.floor(Math.min(FROM, ...starts, ...open));
  const to = night.late ? 24 : Math.min(24, Math.ceil(Math.max(TO, ...ends, ...shut)));
  const freeAt: number[] = [];
  const leaves = timed.map((m, i): Leaf => {
    const left = ((starts[i] ?? from) - from) * HOUR_PX;
    const lasts = Math.max(6, (hourOn(date, endOf(m, zone), zone) - (starts[i] ?? from)) * HOUR_PX);
    const width = Math.max(LEAF_PX, lasts - 4);
    const open = freeAt.findIndex((free) => free <= left);
    const row = open === -1 ? freeAt.length : open;
    freeAt[row] = left + width + LEAF_GAP;
    return { m, left, width, lasts, row };
  });
  return {
    date,
    key: date.getTime(),
    start,
    end,
    x,
    width: (to - from) * HOUR_PX,
    from,
    to,
    leaves,
    rows: Math.max(1, freeAt.length),
    allDay: list.filter(isAllDay),
  };
}

/** Whether `m`, opened where it stands, would cover another of its day's meetings. */
export function wouldCover(m: CalendarMeeting, day: readonly CalendarMeeting[]): boolean {
  if (isAllDay(m)) return false;
  const hour = 3_600_000;
  const least = (LEAF_PX / HOUR_PX) * hour;
  const from = Date.parse(m.start);
  const to = Math.max(Date.parse(m.end), from + (OPEN_PX / HOUR_PX) * hour);
  return day.some(
    (o) =>
      o.id !== m.id &&
      !isAllDay(o) &&
      Date.parse(o.start) < to &&
      Math.max(Date.parse(o.end), Date.parse(o.start) + least) > from,
  );
}

const NONE: ReadonlySet<number> = new Set();

/** The month's days and the day either side of it, end to end. */
export function planMonth(
  y: number,
  mo: number,
  meetings: readonly CalendarMeeting[],
  now: number,
  zone?: Zone,
  /** The nights the user opened, each by the day before it. */
  nights: ReadonlySet<number> = NONE,
): DayPlan[] {
  const length = new Date(y, mo + 1, 0).getDate();
  let x = 0;
  return Array.from({ length: length + 2 }, (_, i) => {
    const date = new Date(y, mo, i);
    const list = onDay(meetings, date.getFullYear(), date.getMonth(), date.getDate(), zone);
    const before = new Date(y, mo, i - 1).getTime();
    const night = { early: nights.has(before), late: nights.has(date.getTime()) };
    const plan = planDay(date, list, now, x, night, zone);
    x += plan.width + NIGHT_PX;
    return plan;
  });
}

export const lengthOfLane = (plans: readonly DayPlan[]) => {
  const last = plans.at(-1);
  return last ? last.x + last.width : 0;
};

/** The day a place along the lane is in; a night belongs to the day before it. */
export const dayAt = (plans: readonly DayPlan[], x: number): DayPlan | undefined =>
  plans.filter((plan) => plan.x <= x).at(-1) ?? plans[0];

/** Where an hour of a day stands along the lane. */
export const placeOf = (plan: DayPlan, hour: number) => plan.x + (hour - plan.from) * HOUR_PX;

/** The time a place across a day's own hours is. */
export const timeIn = (plan: DayPlan, px: number, zone?: Zone): number =>
  instantOf(plan.date, Math.round((plan.from + px / HOUR_PX) * 60), zone);
