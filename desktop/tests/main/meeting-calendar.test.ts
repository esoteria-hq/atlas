// A slow calendar read never blocks OS call detection, and stale profiles cannot replace history.
import { expect, it } from "vitest";
import { MeetingCalendar } from "../../src/main/meetings/calendar-feed";
import { MeetingController } from "../../src/main/meetings/controller";
import type { CalendarListResult } from "../../src/contract/generated";
it("offers an unscheduled call while the calendar request is still pending", () => {
  const now = Date.parse("2026-10-10T09:00:00Z");
  const calendar = new MeetingCalendar(
    () => new Promise<CalendarListResult>(() => undefined),
    () => ({ serverUrl: "https://atlas.example", token: "rep" }),
  );
  const controller = new MeetingController({
    now: () => now,
    idle: () => true,
    show: () => undefined,
    changed: () => undefined,
    open: async () => undefined,
    capture: async () => {
      throw new Error("Not capturing");
    },
    decided: () => false,
    decide: () => undefined,
    rest: () => undefined,
    cue: () => undefined,
    microphone: async () => true,
    micSettings: () => undefined,
    repAddresses: () => [],
    openBrief: () => undefined,
  });
  controller.tick(calendar.meetings(now), "zoom");
  controller.tick(calendar.meetings(now + 5000), "zoom");
  expect(controller.offer).not.toBeNull();
});

it("discards a late calendar reply from a previous profile", async () => {
  let owner = { serverUrl: "https://atlas.example", token: "first" };
  let finish: (result: CalendarListResult) => void = () => undefined;
  const calendar = new MeetingCalendar(
    () =>
      new Promise<CalendarListResult>((resolve) => {
        finish = resolve;
      }),
    () => owner,
  );
  const now = Date.parse("2026-10-10T09:00:00Z");
  calendar.meetings(now);
  const old = finish;
  owner = { ...owner, token: "second" };
  calendar.meetings(now + 5000);
  old({
    calendar: "connected",
    accounts: [],
    meetings: [
      {
        id: "old",
        title: "Old profile",
        start: "2026-10-10T09:00:00Z",
        end: "2026-10-10T10:00:00Z",
        attendees: [],
        transcript_state: "absent",
        brief_state: "absent",
        write_up_state: "absent",
      },
    ],
  });
  await Promise.resolve();
  expect(calendar.meetings(now + 10000)).toEqual([]);
  calendar.close();
  finish({ calendar: "connected", accounts: [], meetings: [] });
});
