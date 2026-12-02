// The free blocks a meeting can go in (Akash, 2026-10-11: scheduling is picking a time block, not
// typing one): working hours on the next working days, on the half hour, long enough for the
// meeting, clear of the rep's own meetings and, where Atlas can see them, every guest's.

import type { Busy, Meeting } from "../../api/meetings";

/** One block to pick. */
export interface FreeBlock {
  start: Date;
  end: Date;
}

/** One working day's blocks. */
export interface FreeDay {
  day: Date;
  blocks: FreeBlock[];
}

/** Working hours, as hours of the rep's day: blocks start at 9 and end by 6. */
export const WORK_FROM = 9;
export const WORK_TO = 18;
/** How soon a block may start: not in the next quarter hour. */
const LEAD_MS = 15 * 60_000;
const STEP_MS = 30 * 60_000;

/** Whether a meeting of the rep's holds their time: not a whole-day event, and not one they
 * declined, which free/busy counts as free. */
export const holdsTime = (m: Meeting) => !m.allDay && !m.declined;

const overlaps = (from: number, to: number, busy: readonly Busy[]) =>
  busy.some((b) => Date.parse(b.start) < to && Date.parse(b.end) > from);

/** The next `days` working days from `now` (today included while blocks remain), each with the
 * blocks of `minutes` that fit between everyone's busy times. */
export function freeDays(
  now: number,
  minutes: number,
  busy: readonly Busy[],
  days = 5,
  /** Where the days start (a later week); never before now. */
  from = now,
): FreeDay[] {
  const out: FreeDay[] = [];
  const day = new Date(Math.max(from, now));
  day.setHours(0, 0, 0, 0);
  for (let tries = 0; out.length < days && tries < 14; tries++) {
    const weekday = day.getDay();
    if (weekday !== 0 && weekday !== 6) {
      const blocks: FreeBlock[] = [];
      const open = new Date(day);
      open.setHours(WORK_FROM, 0, 0, 0);
      const close = new Date(day);
      close.setHours(WORK_TO, 0, 0, 0);
      for (let t = open.getTime(); t + minutes * 60_000 <= close.getTime(); t += STEP_MS) {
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

/** The busy spans not wholly covered by the rep's own meetings: busy time with no name to draw
 * (another of the rep's calendars), so a meeting already drawn by name isn't drawn twice. */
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

/** "2:30 pm", "10 am". */
export function clock(d: Date): string {
  const h = d.getHours() % 12 || 12;
  const m = d.getMinutes();
  return `${h}${m ? `:${String(m).padStart(2, "0")}` : ""} ${d.getHours() < 12 ? "am" : "pm"}`;
}

/** "Tue, Oct 13". */
export function dayName(d: Date): string {
  return d.toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" });
}
