// The free blocks a meeting can go in: working hours on the next working days, on the half hour.

import type { Busy, CalendarMeeting } from "../../api/meetings";
import { dayOf, instantOf, type Zone } from "../../lib/day-clock";

export interface FreeBlock {
  start: Date;
  end: Date;
}

export interface FreeDay {
  day: Date;
  blocks: FreeBlock[];
}

export const WORK_FROM = 9;
export const WORK_TO = 18;
const LEAD_MS = 15 * 60_000;
const STEP_MS = 30 * 60_000;

/** Not a whole-day event, nor one declined, which free/busy counts as free. */
export const holdsTime = (m: CalendarMeeting) => !m.allDay && !m.flags?.declined;

const overlaps = (from: number, to: number, busy: readonly Busy[]) =>
  busy.some((b) => Date.parse(b.start) < to && Date.parse(b.end) > from);

export function freeDays(
  now: number,
  minutes: number,
  busy: readonly Busy[],
  days = 5,
  from = now,
  zone?: Zone,
): FreeDay[] {
  const out: FreeDay[] = [];
  const day = dayOf(Math.max(from, now), zone);
  for (let tries = 0; out.length < days && tries < 14; tries++) {
    const weekday = day.getDay();
    if (weekday !== 0 && weekday !== 6) {
      const blocks: FreeBlock[] = [];
      const open = instantOf(day, WORK_FROM * 60, zone);
      const close = instantOf(day, WORK_TO * 60, zone);
      for (let t = open; t + minutes * 60_000 <= close; t += STEP_MS) {
        const end = t + minutes * 60_000;
        if (t < now + LEAD_MS || overlaps(t, end, busy)) continue;
        blocks.push({ start: new Date(t), end: new Date(end) });
      }
      if (blocks.length || out.length) out.push({ day: new Date(day), blocks });
    }
    day.setDate(day.getDate() + 1);
  }
  return out;
}

export function unnamedBusy(spans: readonly Busy[], meetings: readonly Busy[]): Busy[] {
  const sorted = [...meetings].sort((a, b) => Date.parse(a.start) - Date.parse(b.start));
  return spans.filter((span) => {
    let covered = Date.parse(span.start);
    const end = Date.parse(span.end);
    for (const m of sorted) {
      if (Date.parse(m.end) <= covered) continue;
      if (Date.parse(m.start) > covered) break;
      covered = Date.parse(m.end);
      if (covered >= end) return false;
    }
    return true;
  });
}

export function dayName(d: Date, zone: Zone): string {
  return dayOf(d.getTime(), zone).toLocaleDateString("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
  });
}
