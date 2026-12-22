// An all-day event is on its own dates in every time zone, in the day's list and what comes next.
import { afterEach, expect, it } from "vitest";
import type { CalendarMeeting } from "../../src/renderer/api/meetings";
import {
  comingAfter,
  dayName,
  onDay,
  startOf,
} from "../../src/renderer/app/calendar/calendar-words";

const zone = process.env.TZ;
afterEach(() => {
  process.env.TZ = zone;
});

const holiday = {
  id: "holiday",
  title: "Company holiday",
  start: "2026-12-25T00:00:00Z",
  end: "2026-12-26T00:00:00Z",
  allDay: { from: "2026-12-25", to: "2026-12-26" },
  attendees: [],
} as unknown as CalendarMeeting;

it.each(["America/Los_Angeles", "America/New_York", "UTC", "Europe/Berlin", "Asia/Kolkata"])(
  "an all-day event on the 25th is on the 25th in %s",
  (where) => {
    process.env.TZ = where;
    const now = new Date(2026, 11, 22, 9).getTime();
    expect(dayName(startOf(holiday), now)).toBe("Fri Dec 25");
    expect(onDay([holiday], 2026, 11, 25)).toEqual([holiday]);
    expect(onDay([holiday], 2026, 11, 24)).toEqual([]);
    expect(comingAfter([holiday], new Date(2026, 11, 24), now)).toEqual([holiday]);
    expect(comingAfter([holiday], new Date(2026, 11, 25), now)).toEqual([]);
  },
);
