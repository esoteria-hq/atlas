// Times as Atlas says them: a clock, then today, yesterday, a date, or a date in another year.
import { describe, expect, it } from "vitest";
import { dayStartIn, pastWhenOf, shortWhenOf, whenOf } from "../../src/renderer/lib/time";

describe("times", () => {});

describe("times on the user's own clock", () => {
  const now = new Date("2026-10-12T15:00:00Z");
  const late = new Date("2026-10-12T03:30:00Z");

  it("says the day and the hour it was there", () => {
    expect(pastWhenOf(late, now, "America/New_York")).toBe("yesterday 11:30 pm");
    expect(pastWhenOf(late, now, "Asia/Tokyo")).toBe("yesterday 12:30 pm");
    expect(whenOf(late, now, "America/New_York")).toBe("yesterday 11:30 pm");
    expect(shortWhenOf(late, now, "America/New_York")).toBe("Yesterday");
    expect(shortWhenOf(late, now, "Europe/Paris")).toBe("5:30 am");
    expect(whenOf(new Date("2026-01-01T03:00:00Z"), now, "America/New_York")).toBe("Dec 31, 2025");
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
