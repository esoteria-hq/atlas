// The Calendar's clock is the user's own zone, whatever the computer's: where a meeting and now
// stand, what a press on a free hour takes, and what New meeting sends.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { CalendarMeeting } from "../../src/renderer/api/meetings";
import { onDay, timeOf, whenWord } from "../../src/renderer/app/calendar/calendar-words";
import {
  clockIn,
  dayOf,
  dayStart,
  instantFrom,
  instantOf,
  spanIn,
  wallText,
} from "../../src/renderer/lib/day-clock";
import { HOUR_PX, planMonth, timeIn } from "../../src/renderer/app/calendar/day-lane";
import { freeDays } from "../../src/renderer/app/calendar/free-blocks";
import { firstStart } from "../../src/renderer/app/calendar/NewMeetingForm";
import { marksOf } from "../../src/renderer/app/person/line-of-days";
import { FakeMeetings } from "./fake-meetings";
import { openMainWindow, railTo } from "./open-main-window";

const TOKYO = "Asia/Tokyo";
const HONOLULU = "Pacific/Honolulu";
const NEW_YORK = "America/New_York";
const call = (start: string, end: string): CalendarMeeting => ({
  id: "call",
  title: "Globex renewal call",
  start,
  end,
  attendees: ["Marcus Lee"],
  brief: { state: "absent" },
});

describe("the user's own clock", () => {
  it("reads an instant's day and time there", () => {
    const at = Date.parse("2026-10-09T23:30:00Z");
    expect(clockIn(at, TOKYO)).toBe("8:30 am");
    expect(dayOf(at, TOKYO)).toEqual(new Date(2026, 9, 10));
    expect(clockIn(at, HONOLULU)).toBe("1:30 pm");
    expect(dayOf(at, HONOLULU)).toEqual(new Date(2026, 9, 9));
    expect(spanIn(at, at + 3_600_000, TOKYO)).toBe("8:30 to 9:30 am");
  });

  it("finds the instant a day and time there are, across the clocks' change", () => {
    expect(instantOf(new Date(2026, 9, 9), 9 * 60, TOKYO)).toBe(Date.parse("2026-10-09T00:00Z"));
    // New York's clocks go back at 2 am on November 1 and on at 2 am on March 8.
    expect(dayStart(new Date(2026, 10, 1), NEW_YORK)).toBe(Date.parse("2026-11-01T04:00Z"));
    expect(instantOf(new Date(2026, 10, 1), 9 * 60, NEW_YORK)).toBe(
      Date.parse("2026-11-01T14:00Z"),
    );
    expect(dayStart(new Date(2026, 10, 2), NEW_YORK)).toBe(Date.parse("2026-11-02T05:00Z"));
    const skipped = instantOf(new Date(2026, 2, 8), 2 * 60 + 30, NEW_YORK);
    expect(wallText(skipped, NEW_YORK)).toBe("2026-03-08T03:30");
  });

  it("a form's day and time come back as they were typed", () => {
    const text = "2026-10-09T14:30";
    expect(wallText(instantFrom(text, HONOLULU), HONOLULU)).toBe(text);
    expect(instantFrom("", HONOLULU)).toBeNaN();
  });

  it("a zone no one knows is this computer's clock", () => {
    const at = new Date(2026, 9, 9, 14, 30).getTime();
    expect(clockIn(at, "Mars/Olympus")).toBe("2:30 pm");
  });

  it("puts a meeting on the day and hour it has there", () => {
    const late = call("2026-10-09T23:30:00Z", "2026-10-10T00:30:00Z");
    expect(onDay([late], 2026, 9, 10, TOKYO)).toEqual([late]);
    expect(onDay([late], 2026, 9, 9, TOKYO)).toEqual([]);
    expect(timeOf(late, TOKYO)).toBe("8:30 am");
    expect(whenWord(late, Date.parse("2026-10-09T20:00:00Z"), false, TOKYO)).toBe(
      "at 8:30 am today",
    );
    const plan = planMonth(2026, 9, [late], Date.parse("2026-10-01T00:00Z"), TOKYO)[10];
    if (!plan) throw new Error("no day");
    expect(plan.leaves[0]?.left).toBe(HOUR_PX / 2);
    expect(timeIn(plan, HOUR_PX / 2, TOKYO)).toBe(Date.parse(late.start));
  });

  it("offers its working hours, and starts a new meeting at 9 there", () => {
    const now = Date.parse("2026-10-08T12:00:00Z");
    const [first] = freeDays(now, 30, [], 1, now, HONOLULU);
    expect(first?.blocks[0]?.start.toISOString()).toBe("2026-10-08T19:00:00.000Z");
    expect(firstStart(new Date(2026, 9, 9), new Date(now), HONOLULU).toISOString()).toBe(
      "2026-10-09T19:00:00.000Z",
    );
  });
});

describe("on the page, in a zone that isn't the computer's", () => {
  // Noon in Honolulu on October 8.
  const NOW = new Date("2026-10-08T22:00:00Z");
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(NOW);
  });
  afterEach(() => vi.useRealTimers());
  const zone = { timeZone: async () => ({ name: HONOLULU, from: null }) };
  const day = () => screen.getByRole("complementary", { name: "The day" });

  it("now, a meeting and a new one all stand on the user's clock", async () => {
    const made: string[][] = [];
    const meetings = new FakeMeetings([call("2026-10-09T00:30:00Z", "2026-10-09T01:00:00Z")]);
    const { user } = await openMainWindow({
      sources: {
        ...zone,
        meetings: async (from, to) => ({
          meetings: meetings.meetings.filter(
            (m) => Date.parse(m.end) > from && Date.parse(m.start) < to,
          ),
          calendar: "connected",
          connection_id: "mine",
          accounts: [{ id: "mine", address: "sam@example.com", provider: "google" }],
        }),
        createMeeting: async ({ start, end }: { start: string; end: string }) => {
          made.push([start, end]);
          return null;
        },
      },
    });
    await railTo(user, "Calendar");
    await waitFor(() => expect(day()).toHaveTextContent("Thursday 8"));
    await waitFor(() =>
      expect(within(day()).getByRole("button", { expanded: true })).toHaveTextContent(
        "2:30 to 3 pm",
      ),
    );
    expect(day().querySelector(".lane-clock")).toHaveTextContent("12 pm");

    const track = day().querySelector<HTMLElement>(".lane-track");
    if (!track) throw new Error("no hours");
    track.getBoundingClientRect = () => new DOMRect(0, 0, 12 * HOUR_PX, 300);
    fireEvent.pointerDown(track, { button: 0, clientX: 9 * HOUR_PX + 4 });
    fireEvent.pointerUp(window);
    const form = within(await screen.findByRole("dialog", { name: "New meeting" }));
    expect(form.getByRole("combobox", { name: /^Starts/ })).toHaveValue("5 pm");
    await user.type(form.getByRole("textbox", { name: "Title" }), "Pricing");
    await user.click(form.getByRole("button", { name: "Create meeting" }));
    await waitFor(() =>
      expect(made).toEqual([["2026-10-09T03:00:00.000Z", "2026-10-09T03:30:00.000Z"]]),
    );
  });
});

describe("the other pages that say a meeting's time", () => {
  // Noon in Honolulu on October 8: the call is at 2:30 pm that day there.
  const NOW = new Date("2026-10-08T22:00:00Z");
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(NOW);
  });
  afterEach(() => vi.useRealTimers());

  it("⌘K has today's meetings by the user's day and clock", async () => {
    const meetings = new FakeMeetings([
      call("2026-10-09T00:30:00Z", "2026-10-09T01:00:00Z"),
      { ...call("2026-10-09T20:00:00Z", "2026-10-09T21:00:00Z"), id: "next", title: "Globex next" },
    ]);
    const { user } = await openMainWindow({
      sources: { ...meetings.sources, timeZone: async () => ({ name: HONOLULU, from: null }) },
    });
    await user.keyboard("{Meta>}k{/Meta}");
    await user.type(screen.getByRole("combobox", { name: "Search" }), "globex");
    const results = screen.getByRole("listbox", { name: "Results" });
    const row = await within(results).findByRole("option", { name: /Globex renewal call/ });
    expect(row).toHaveTextContent("Today · 2:30 pm");
    // Tomorrow there, though it is within a day of now.
    expect(within(results).queryByRole("option", { name: /Globex next/ })).toBeNull();
  });

  it("a person's line has a meeting on the day it is there", () => {
    const [mark] = marksOf({
      sections: [],
      meetings: [call("2026-10-09T05:00:00Z", "2026-10-09T06:00:00Z")],
      deals: [],
      reminder: { id: "r1", day: "2026-10-08", what: "Send the quote" },
      now: NOW.getTime(),
      zone: HONOLULU,
    }).filter((one) => one.kind === "reminder");
    expect(mark?.at).toBe(Date.parse("2026-10-08T22:00:00Z"));
  });
});
