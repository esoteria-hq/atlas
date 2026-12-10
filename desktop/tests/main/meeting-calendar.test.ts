// A slow calendar read never blocks OS call detection, and stale profiles cannot replace history.
import { expect, it } from "vitest";
import { CALENDAR_FALLBACK_MS, MeetingCalendar } from "../../src/main/meetings/calendar-feed";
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

it("refreshes on fallback interval and immediately after invalidate()", async () => {
  let reads = 0;
  const calendar = new MeetingCalendar(
    async () => {
      reads += 1;
      return { calendar: "connected", accounts: [], meetings: [] };
    },
    () => ({ serverUrl: "https://atlas.example", token: "tok" }),
  );
  const t0 = Date.parse("2026-10-10T09:00:00Z");
  const flush = () => new Promise((resolve) => setTimeout(resolve, 0));
  calendar.meetings(t0);
  await flush();
  expect(reads).toBe(1);

  calendar.meetings(t0 + CALENDAR_FALLBACK_MS - 1);
  await flush();
  expect(reads).toBe(1);

  calendar.invalidate();
  calendar.meetings(t0 + 60_000);
  await flush();
  expect(reads).toBe(2);

  calendar.meetings(t0 + 60_000 + CALENDAR_FALLBACK_MS);
  await flush();
  expect(reads).toBe(3);
  calendar.close();
});
