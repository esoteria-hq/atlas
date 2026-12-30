// The Calendar's days end to end: where each hour and meeting stands, which free time a press or a
// pull takes, and going from meeting to meeting along them.
import { fireEvent, screen, within, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { CalendarMeeting } from "../../src/renderer/api/meetings";
import {
  dayAt,
  HOUR_PX,
  LEAF_PX,
  placeOf,
  planMonth,
  timeIn,
  wouldCover,
} from "../../src/renderer/app/calendar/day-lane";
import { type FreeDay, freeSlot, pulledSlot } from "../../src/renderer/app/calendar/free-hour";
import { FakeMeetings } from "./fake-meetings";
import { openMainWindow, railTo } from "./open-main-window";

const NOW = new Date(2026, 9, 9, 9, 30);
const on = (day: number, hour: number, minute = 0) => new Date(2026, 9, day, hour, minute);
const meeting = (id: string, from: Date, to: Date, more: Partial<CalendarMeeting> = {}) => ({
  id,
  title: `Call ${id}`,
  start: from.toISOString(),
  end: to.toISOString(),
  attendees: ["Marcus Lee"],
  brief: { state: "absent" } as const,
  ...more,
});
const planOf = (day: number, meetings: CalendarMeeting[], now = NOW) => {
  const plan = planMonth(2026, 9, meetings, now.getTime())[day];
  if (!plan) throw new Error("no such day");
  return plan;
};

describe("the days end to end", () => {
  it("runs a day past the month either way, a night's gap between two days", () => {
    const plans = planMonth(2026, 9, [], NOW.getTime());
    expect(plans.map((plan) => plan.date.getDate()).slice(0, 2)).toEqual([30, 1]);
    expect(plans.at(-1)?.date).toEqual(new Date(2026, 10, 1));
    const [first, second] = plans;
    if (!first || !second) throw new Error("no days");
    expect(second.x).toBeGreaterThan(first.x + first.width);
    // The night belongs to the day before it.
    expect(dayAt(plans, second.x - 1)).toBe(first);
    expect(dayAt(plans, second.x)).toBe(second);
  });

  it("stands a meeting at its hour; a short one keeps room for its name and says how long it is", () => {
    const plan = planOf(14, [meeting("a", on(14, 10), on(14, 10, 30))]);
    expect(plan.leaves).toMatchObject([
      { left: 2 * HOUR_PX, width: LEAF_PX, lasts: HOUR_PX / 2, row: 0 },
    ]);
    expect(timeIn(plan, 2 * HOUR_PX)).toBe(on(14, 10).getTime());
    expect(placeOf(plan, 10)).toBe(plan.x + 2 * HOUR_PX);
  });

  it("steps meetings down in rows only where their leaves would meet", () => {
    const plan = planOf(14, [
      meeting("a", on(14, 9), on(14, 9, 30)),
      meeting("b", on(14, 9, 30), on(14, 10)),
      meeting("c", on(14, 12), on(14, 14)),
    ]);
    expect(plan.leaves.map((leaf) => [leaf.m.id, leaf.row])).toEqual([
      ["a", 0],
      ["b", 1],
      ["c", 0],
    ]);
    expect(plan.rows).toBe(2);
  });

  it("opens its hours for an early call, a late one, and one whose leaf runs past the evening", () => {
    const early = planOf(14, [meeting("a", on(14, 6, 30), on(14, 7))]);
    expect([early.from, early.to]).toEqual([6, 20]);
    const late = planOf(14, [meeting("a", on(14, 19, 30), on(14, 20))]);
    expect(late.to).toBe(21);
  });

  it("opens a day's next meeting by itself only where that covers no other", () => {
    const one = meeting("a", on(9, 14), on(9, 14, 30));
    expect(wouldCover(one, [one, meeting("b", on(9, 17), on(9, 18))])).toBe(false);
    expect(wouldCover(one, [one, meeting("b", on(9, 15), on(9, 16))])).toBe(true);
    expect(wouldCover(one, [one, meeting("b", on(9, 13, 30), on(9, 14))])).toBe(true);
  });
});

describe("the free time under the hand", () => {
  const day: FreeDay = {
    start: on(9, 8).getTime(),
    end: on(9, 20).getTime(),
    meetings: [meeting("a", on(9, 11), on(9, 12)), meeting("b", on(9, 12, 15), on(9, 13))],
    now: NOW.getTime(),
  };
  const span = (from: Date, to: Date) => ({ start: from.getTime(), end: to.getTime() });

  it("is the half hour there, cut short by the next meeting", () => {
    expect(freeSlot(day, on(9, 10, 5).getTime())).toEqual(span(on(9, 10), on(9, 10, 30)));
    expect(freeSlot(day, on(9, 10, 50).getTime())).toEqual(span(on(9, 10, 45), on(9, 11)));
    expect(freeSlot(day, on(9, 12, 5).getTime())).toEqual(span(on(9, 12), on(9, 12, 15)));
  });

  it("is none where the time is taken or gone, and a declined meeting takes none", () => {
    expect(freeSlot(day, on(9, 11, 20).getTime())).toBeNull();
    expect(freeSlot(day, on(9, 9).getTime())).toBeNull();
    const declined = meeting("no", on(9, 15), on(9, 16), { flags: { declined: true } });
    expect(freeSlot({ ...day, meetings: [declined] }, on(9, 15).getTime())).not.toBeNull();
  });

  it("pulled, runs from where it was taken either way, to the quarter hour, never into the past", () => {
    const from = on(9, 14).getTime();
    expect(pulledSlot(day, from, on(9, 15, 20).getTime())).toEqual(span(on(9, 14), on(9, 15, 15)));
    expect(pulledSlot(day, from, on(9, 13, 2).getTime())).toEqual(span(on(9, 13), on(9, 14, 15)));
    expect(pulledSlot(day, from, on(9, 6).getTime())).toEqual(span(on(9, 9, 30), on(9, 14, 15)));
    expect(pulledSlot(day, from, on(9, 23).getTime())).toEqual(span(on(9, 14), on(9, 20)));
  });
});

describe("on the page", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(NOW);
  });
  afterEach(() => vi.useRealTimers());

  const day = () => screen.getByRole("complementary", { name: "The day" });

  async function open(meetings: CalendarMeeting[], more = {}) {
    const fake = new FakeMeetings(meetings);
    const page = await openMainWindow({ sources: { ...fake.sources, ...more } });
    await railTo(page.user, "Calendar");
    await screen.findByRole("button", { name: /^Friday, October 9, today, / });
    return page;
  }

  it("a pull across free hours opens New meeting on that time, its day kept", async () => {
    await open([], { createMeeting: async () => null });
    const track = day().querySelector<HTMLElement>(".lane-track");
    if (!track) throw new Error("no hours");
    track.getBoundingClientRect = () => new DOMRect(0, 0, 12 * HOUR_PX, 300);
    const px = (hour: number) => (hour - 8) * HOUR_PX;

    fireEvent.pointerMove(track, { clientX: px(13) + 10 });
    expect(day()).toHaveTextContent("1 to 1:30 pm");
    fireEvent.pointerDown(track, { button: 0, clientX: px(13) + 10 });
    fireEvent.pointerMove(window, { clientX: px(15) + 2 });
    expect(day()).toHaveTextContent("1 to 3 pm");
    fireEvent.pointerUp(window);

    const form = await screen.findByRole("dialog", { name: "New meeting" });
    expect(within(form).getByRole("textbox", { name: "Title" })).toHaveFocus();
    expect(within(form).getByRole("combobox", { name: /^Starts/ })).toHaveValue("1 pm");
    expect(within(form).getByRole("combobox", { name: /^Ends/ })).toHaveValue("3 pm");
    expect(within(form).getByRole("button", { name: /^Day, .*Oct 9/ })).toBeVisible();
  });

  it("Escape while it is pulled puts it back: nothing is left, and letting go opens nothing", async () => {
    await open([], { createMeeting: async () => null });
    const track = day().querySelector<HTMLElement>(".lane-track");
    if (!track) throw new Error("no hours");
    track.getBoundingClientRect = () => new DOMRect(0, 0, 12 * HOUR_PX, 300);
    fireEvent.pointerDown(track, { button: 0, clientX: 800 });
    fireEvent.pointerMove(window, { clientX: 1200 });
    expect(day().querySelector(".lane-slot")).not.toBeNull();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(day().querySelector(".lane-slot")).toBeNull();
    fireEvent.pointerUp(window);
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("Escape puts away the meeting that stands open on arrival", async () => {
    const { user } = await open([meeting("one", on(9, 14), on(9, 14, 30))]);
    expect(within(day()).getByRole("button", { expanded: true })).toHaveTextContent("Call one");
    await user.keyboard("{Escape}");
    expect(within(day()).queryByRole("button", { expanded: true })).toBeNull();
  });

  it("a night pressed opens its hours on both sides, and folds again", async () => {
    const { user } = await open([]);
    expect(day()).not.toHaveTextContent("midnight");
    await user.click(screen.getByRole("button", { name: "Open Friday night" }));
    expect(day()).toHaveTextContent("11 pmmidnight");
    expect(screen.getByRole("group", { name: "Saturday, October 10" })).toHaveTextContent("1 am");
    await user.click(screen.getByRole("button", { name: "Fold Friday night" }));
    expect(day()).not.toHaveTextContent("midnight");
  });

  it("where no meeting can be made, a free hour offers nothing", async () => {
    await open([]);
    const track = day().querySelector<HTMLElement>(".lane-track");
    if (!track) throw new Error("no hours");
    fireEvent.pointerMove(track, { clientX: 900 });
    expect(day().querySelector(".lane-slot")).toBeNull();
  });

  it("a busy day opens on all of its meetings, none over another; a press opens one", async () => {
    const { user } = await open([
      meeting("one", on(9, 14), on(9, 14, 30)),
      meeting("two", on(9, 14, 30), on(9, 15)),
    ]);
    expect(within(day()).queryByRole("button", { expanded: true })).toBeNull();
    await user.click(within(day()).getByRole("button", { name: /Call two/ }));
    expect(within(day()).getByRole("button", { expanded: true })).toHaveTextContent("Call two");
    await user.keyboard("{Escape}");
    expect(within(day()).queryByRole("button", { expanded: true })).toBeNull();
    expect(within(day()).getByRole("button", { name: /Call two/ })).toHaveFocus();
  });

  it("the arrows go from meeting to meeting, and a letter is left for Atlas", async () => {
    const { user } = await open([
      meeting("one", on(9, 14), on(9, 14, 30)),
      meeting("two", on(9, 17), on(9, 18)),
      meeting("next", on(10, 9), on(10, 10)),
    ]);
    within(day())
      .getByRole("button", { name: /Call one/ })
      .focus();
    await user.keyboard("{ArrowRight}");
    expect(screen.getByRole("button", { name: /Call two/, expanded: false })).toHaveFocus();
    await user.keyboard("{ArrowRight}");
    expect(
      within(screen.getByRole("group", { name: "Saturday, October 10" })).getByRole("button", {
        name: /Call next/,
      }),
    ).toHaveFocus();
    await user.keyboard("{ArrowLeft}");
    expect(within(day()).getByRole("button", { name: /Call two/ })).toHaveFocus();

    await user.click(screen.getByRole("button", { name: /^Tuesday, October 20/ }));
    await user.keyboard("t");
    expect(day()).toHaveTextContent("Tuesday 20");
  });
});

describe("what the day says once, and what comes next", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(NOW);
  });
  afterEach(() => vi.useRealTimers());

  async function open(meetings: CalendarMeeting[]) {
    const page = await openMainWindow({ sources: new FakeMeetings(meetings).sources });
    await railTo(page.user, "Calendar");
    await screen.findByRole("button", { name: /^Friday, October 9, today, / });
    return page;
  }

  it("a past call nothing came of says so in one line, not a row each", async () => {
    const { user } = await open([meeting("past", on(8, 10), on(8, 11))]);
    await user.click(screen.getByRole("button", { name: /^Thursday, October 8/ }));
    const day = within(screen.getByRole("complementary", { name: "The day" }));
    expect(day.getAllByText("Not recorded")).toHaveLength(1);
    expect(day.queryByText("The transcript")).toBeNull();
  });

  it("the next meeting has a key of its own that goes to it once the lane is past it", async () => {
    const { user } = await open([
      meeting("next", on(12, 14), on(12, 15)),
      meeting("later", on(13, 9), on(13, 10)),
    ]);
    await user.click(screen.getByRole("button", { name: /^Tuesday, October 20/ }));
    await user.click(screen.getByRole("button", { name: "Next: Call next, Mon Oct 12, 2 pm" }));
    const day = screen.getByRole("complementary", { name: "The day" });
    expect(day).toHaveTextContent("Monday 12");
    const leaf = within(day).getByRole("button", { expanded: true });
    expect(leaf).toHaveTextContent("Call next");
    // The key pressed is gone, and the meeting it went to has the cursor.
    await waitFor(() => expect(leaf).toHaveFocus());
  });
});
