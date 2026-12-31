// Which meetings and waiting cards are about someone: by their name or address, a company by its
// domain, and never by a name that only looks alike.
import { expect, it } from "vitest";
import type { CalendarMeeting } from "../../src/renderer/api/meetings";
import { isThem, meetingsWith, nextOf, themOf } from "../../src/renderer/app/calendar/with-them";

const PRIYA = themOf({ names: ["Priya Shah"], handles: ["Priya@Acme.com", "+1 555 0100"] });
const ACME = themOf({ names: [], handles: [], domains: ["acme.com"] });
const NOW = new Date(2026, 9, 9, 12).getTime();

const meeting = (id: string, day: number, attendees: string[], declined = false) =>
  ({
    id,
    title: id,
    start: new Date(2026, 9, day, 15).toISOString(),
    end: new Date(2026, 9, day, 16).toISOString(),
    attendees,
    brief: { state: "absent" },
    flags: { declined },
  }) satisfies CalendarMeeting;

it("knows someone by their name, their address, or their address after their name", () => {
  for (const said of ["Priya Shah", "priya@acme.com", "P. Shah <priya@acme.com>", "+1 555 0100"])
    expect(isThem(said, PRIYA), said).toBe(true);
  for (const said of ["Priya", "Priya Shahani", "sam@acme.com", ""])
    expect(isThem(said, PRIYA), said).toBe(false);
});

it("knows a company by its own domain and no longer one", () => {
  expect(isThem("sam@acme.com", ACME)).toBe(true);
  expect(isThem("sam@notacme.com", ACME)).toBe(false);
  expect(isThem("sam@acme.com.example", ACME)).toBe(false);
});

it("finds the next meeting with them, past ones and ones the user declined left out", () => {
  const mine = meetingsWith(
    [
      meeting("over", 8, ["Priya Shah"]),
      meeting("declined", 10, ["Priya Shah"], true),
      meeting("later", 20, ["priya@acme.com"]),
      meeting("next", 12, ["Sam Cole", "priya@acme.com"]),
      meeting("others", 10, ["Sam Cole"]),
    ],
    PRIYA,
  );
  expect(mine.map((m) => m.id)).toEqual(["over", "later", "next"]);
  expect(nextOf(mine, NOW)?.id).toBe("next");
});
