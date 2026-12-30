// A shelf's days and times are the user's own, wherever the computer's clock stands.
import { expect, it } from "vitest";
import {
  agoIn,
  dayNamed,
  inWeek,
  monthNamed,
  pastWhenIn,
  shortWhenIn,
} from "../../src/renderer/lib/shelf-days";

const NOW = Date.parse("2026-12-25T02:30:00Z");
const NEW_YORK = "America/New_York";
const TOKYO = "Asia/Tokyo";

it("says a time on the clock of the user's zone", () => {
  const at = Date.parse("2026-12-25T01:10:00Z");
  expect(shortWhenIn(at, NOW, NEW_YORK)).toBe("8:10 pm");
  expect(shortWhenIn(at, NOW, TOKYO)).toBe("10:10 am");
  expect(pastWhenIn(at, NOW, NEW_YORK)).toBe("today 8:10 pm");
});

it("puts a thing in the user's day, not the computer's", () => {
  const at = Date.parse("2026-12-24T03:00:00Z");
  // Late on the 23rd in New York, where it is still the 24th; midday on the 24th in Tokyo.
  expect(shortWhenIn(at, NOW, NEW_YORK)).toBe("Yesterday");
  expect(pastWhenIn(at, NOW, NEW_YORK)).toBe("yesterday 10 pm");
  expect(pastWhenIn(at, NOW, TOKYO)).toBe("yesterday 12 pm");
});

it("names a day within the week, and dates one before it", () => {
  const named = (key: string) => dayNamed(key, "2026-12-25");
  expect(named("2026-12-25").label).toBe("Today");
  expect(named("2026-12-24").label).toBe("Yesterday");
  expect(named("2026-12-23")).toEqual({ label: "Wednesday", leaf: { day: "23", over: "Dec" } });
  expect(named("2026-12-18").label).toBe("Dec 18");
  expect(named("2025-11-06").label).toBe("Nov 6, 2025");
  expect(monthNamed("2026-11-06", "2026-12-25")).toBe("November");
  expect(monthNamed("2025-11-06", "2026-12-25")).toBe("November 2025");
});

it("says less the longer ago it was", () => {
  const ago = (days: number) => NOW - days * 86_400_000;
  expect(agoIn(NOW - 2 * 3_600_000, NOW, NEW_YORK)).toBe("2 hours ago");
  expect(agoIn(ago(3), NOW, NEW_YORK)).toBe("Mon 9:30 pm");
  expect(agoIn(ago(30), NOW, NEW_YORK)).toBe("Nov 24");
  expect(shortWhenIn(ago(3), NOW, NEW_YORK)).toBe("Mon");
  expect(inWeek(ago(6), NOW, NEW_YORK)).toBe(true);
  expect(inWeek(ago(7), NOW, NEW_YORK)).toBe(false);
});
