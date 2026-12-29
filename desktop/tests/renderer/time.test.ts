// Times as Atlas says them: a clock, then today, yesterday, a date, or a date in another year.
import { describe, expect, it } from "vitest";
import { dayStartIn } from "../../src/renderer/lib/time";

describe("times", () => {});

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
