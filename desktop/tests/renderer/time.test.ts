// Times as Atlas says them: a clock, then today, yesterday, a date, or a date in another year.
import { describe, expect, it } from "vitest";
import {
  clockOf,
  dayKeyOf,
  dayLabelOf,
  dayStartIn,
  shortWhenOf,
  whenOf,
} from "../../src/renderer/lib/time";

describe("times", () => {
  const now = new Date(2026, 9, 12, 15, 0);

  it("says a clock time with am or pm", () => {
    expect(clockOf(new Date(2026, 9, 12, 0, 5))).toBe("12:05 am");
    expect(clockOf(new Date(2026, 9, 12, 9, 30))).toBe("9:30 am");
    expect(clockOf(new Date(2026, 9, 12, 16, 10))).toBe("4:10 pm");
  });

  it("says today, yesterday, a date, or a date with its year", () => {
    expect(whenOf(new Date(2026, 9, 12, 9, 58), now)).toBe("today 9:58 am");
    expect(whenOf(new Date(2026, 9, 11, 16, 10), now)).toBe("yesterday 4:10 pm");
    expect(whenOf(new Date(2026, 8, 18, 10, 0), now)).toBe("Sep 18");
    expect(whenOf(new Date(2025, 11, 30, 10, 0), now)).toBe("Dec 30, 2025");
  });

  it("names a day beside today: tomorrow, yesterday, else its weekday and date", () => {
    expect(dayLabelOf("2026-10-13", "2026-10-12")).toBe("Tomorrow");
    expect(dayLabelOf("2026-10-11", "2026-10-12")).toBe("Yesterday");
    expect(dayLabelOf("2026-09-28", "2026-10-12")).toBe("Mon Sep 28");
  });

  it("says a clock today, Yesterday, else a weekday and date, never both", () => {
    expect(shortWhenOf(new Date(2026, 9, 12, 6, 2), now)).toBe("6:02 am");
    expect(shortWhenOf(new Date(2026, 9, 11, 18, 5), now)).toBe("Yesterday");
    expect(shortWhenOf(new Date(2026, 8, 28, 6, 5), now)).toBe("Mon Sep 28");
  });

  it("keys a day as YYYY-MM-DD on this computer's clock", () => {
    expect(dayKeyOf(new Date(2026, 9, 2, 23, 59))).toBe("2026-10-02");
  });
});

describe("the start of a day on a zone's clock", () => {
  const startOf = (at: string, zone: string) =>
    new Date(dayStartIn(Date.parse(at), zone)).toISOString();

  it("is midnight there on a normal day and on a day the clocks go back", () => {
    expect(startOf("2026-12-07T06:00:00Z", "Pacific/Honolulu")).toBe("2026-12-06T10:00:00.000Z");
    expect(startOf("2026-11-01T18:00:00Z", "America/New_York")).toBe("2026-11-01T04:00:00.000Z");
    expect(startOf("2026-04-05T18:00:00Z", "America/Santiago")).toBe("2026-04-05T04:00:00.000Z");
  });

  it("is the first moment of the day where the clocks skip its midnight", () => {
    expect(startOf("2026-09-06T18:00:00Z", "America/Santiago")).toBe("2026-09-06T04:00:00.000Z");
    expect(startOf("2026-03-08T18:00:00Z", "America/Havana")).toBe("2026-03-08T05:00:00.000Z");
  });
});
