// The day along its hours: each meeting where it falls, the hours opened to hold what is outside
// them, and two at once side by side.
import { expect, it } from "vitest";
import type { CalendarMeeting } from "../../src/renderer/api/meetings";
import { ribbonOf } from "../../src/renderer/app/calendar/day-ribbon";

const DAY = new Date(2026, 9, 9);
const at = (hour: number, minute = 0) => new Date(2026, 9, 9, hour, minute);
const BASE: CalendarMeeting = {
  id: "base",
  title: "Renewal call",
  start: at(9).toISOString(),
  end: at(10).toISOString(),
  attendees: [],
  brief: { state: "absent" },
};
const meeting = (id: string, from: Date, to: Date): CalendarMeeting => ({
  ...BASE,
  id,
  start: from.toISOString(),
  end: to.toISOString(),
});

it("places a meeting by its hour and as long as it lasts", () => {
  const { from, to, placed } = ribbonOf(DAY, [meeting("a", at(13), at(14))]);
  expect([from, to]).toEqual([8, 18]);
  expect(placed).toMatchObject([{ left: 50, width: 10, lane: 0 }]);
});

it("opens its hours for an early or late meeting, and for the time now", () => {
  const { from, to } = ribbonOf(
    DAY,
    [meeting("a", at(20), at(21, 30))],
    [{ start: at(6, 20).getTime(), end: at(6, 20).getTime() }],
  );
  expect([from, to]).toEqual([6, 22]);
});

it("puts two at once in lanes, and the next one back in the first", () => {
  const { lanes, placed } = ribbonOf(DAY, [
    meeting("a", at(9), at(10)),
    meeting("b", at(9, 30), at(10, 30)),
    meeting("c", at(10), at(11)),
  ]);
  expect(lanes).toBe(2);
  expect(placed.map((p) => [p.of.id, p.lane])).toEqual([
    ["a", 0],
    ["b", 1],
    ["c", 0],
  ]);
});

it("leaves out an all-day meeting, and one that runs past midnight ends with the day", () => {
  const allDay = { ...BASE, id: "off", allDay: { from: "2026-10-09", to: "2026-10-10" } };
  const late = meeting("late", at(23), new Date(2026, 9, 10, 1));
  const { to, placed } = ribbonOf(DAY, [allDay, late]);
  expect(to).toBe(24);
  expect(placed).toHaveLength(1);
  expect((placed[0]?.left ?? 0) + (placed[0]?.width ?? 0)).toBeCloseTo(100);
});
