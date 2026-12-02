// The free blocks Find a time offers: working hours on working days, clear of everyone's busy time.
import { expect, it } from "vitest";
import { freeDays, unnamedBusy } from "../../src/renderer/app/calendar/free-blocks";

const at = (day: number, hour: number, minute = 0) => new Date(2026, 9, day, hour, minute);

it("offers half-hour starts in working hours, skipping busy time, the past and the weekend", () => {
  // Friday Oct 9 at 4:20 pm, busy Monday 10 to 11.
  const days = freeDays(at(9, 16, 20).getTime(), 30, [
    { start: at(12, 10).toISOString(), end: at(12, 11).toISOString() },
  ]);
  const [friday, monday] = days;
  // Friday: only what's left after a quarter hour's lead, ending by 6.
  expect(friday?.blocks.map((b) => b.start.getHours() * 60 + b.start.getMinutes())).toEqual([
    17 * 60,
    17 * 60 + 30,
  ]);
  // The weekend is skipped; Monday starts at 9 and steps round the 10-to-11 meeting.
  expect(monday?.day.getDate()).toBe(12);
  const starts = monday?.blocks.map((b) => b.start.getHours() + b.start.getMinutes() / 60);
  expect(starts?.slice(0, 4)).toEqual([9, 9.5, 11, 11.5]);
  expect(days).toHaveLength(5);
});

it("fits only blocks long enough for the meeting", () => {
  const days = freeDays(at(12, 8).getTime(), 60, [
    { start: at(12, 9, 30).toISOString(), end: at(12, 17).toISOString() },
  ]);
  expect(days[0]?.blocks.map((b) => b.start.getHours())).toEqual([17]);
});

it("draws the rep's busy time unnamed only where no meeting of theirs already covers it", () => {
  const span = (day: number, from: number, to: number) => ({
    start: at(day, from).toISOString(),
    end: at(day, to).toISOString(),
  });
  // Back-to-back meetings 9-10 and 10-11, which free/busy merges into 9-11, and a 2-3 on another
  // calendar of the rep's.
  const meetings = [span(12, 10, 11), span(12, 9, 10)];
  expect(unnamedBusy([span(12, 9, 11), span(12, 14, 15), span(12, 10, 12)], meetings)).toEqual([
    span(12, 14, 15),
    span(12, 10, 12),
  ]);
});
