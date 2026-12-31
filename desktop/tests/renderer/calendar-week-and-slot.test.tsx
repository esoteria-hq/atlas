// The Calendar's week, and the new meeting's time pulled along its day.
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { CalendarMeeting } from "../../src/renderer/api/meetings";
import { DayRibbon } from "../../src/renderer/app/calendar/DayRibbon";
import { FakeMeetings } from "./fake-meetings";
import { openMainWindow, railTo } from "./open-main-window";
import { NOW } from "./people-fixtures";

const meeting = (id: string, title: string, from: Date, hours = 1): CalendarMeeting => ({
  id,
  title,
  start: from.toISOString(),
  end: new Date(from.getTime() + hours * 3_600_000).toISOString(),
  attendees: ["Marcus Lee"],
  brief: { state: "absent" },
});

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

describe("the week", () => {
  async function openWeek(meetings: CalendarMeeting[]) {
    const { user } = await openMainWindow({ sources: new FakeMeetings(meetings).sources });
    await railTo(user, "Calendar");
    await user.click(await screen.findByRole("radio", { name: "Week" }));
    return { user, week: await screen.findByRole("group", { name: "The week" }) };
  }

  it("shows each meeting of the week, opens one on a press, and stays the week on the way back", async () => {
    const { user, week } = await openWeek([
      meeting("tue", "Keel review", new Date(2026, 9, 6, 10)),
      meeting("sun", "Globex call", new Date(2026, 9, 11, 16)),
      meeting("after", "Next week's", new Date(2026, 9, 13, 9)),
    ]);
    expect(within(week).getByRole("button", { name: "10 am, Keel review" })).toBeVisible();
    expect(within(week).getByRole("button", { name: "4 pm, Globex call" })).toBeVisible();
    expect(within(week).queryByRole("button", { name: /Next week's/ })).toBeNull();

    await user.click(within(week).getByRole("button", { name: "4 pm, Globex call" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Globex call" })).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Back" }));
    expect(await screen.findByRole("group", { name: "The week" })).toBeVisible();
    await user.click(screen.getByRole("radio", { name: "Day" }));
  });

  it("the arrows go a week at a time, and a day's name opens that day", async () => {
    const { user } = await openWeek([meeting("after", "Next one", new Date(2026, 9, 13, 9))]);
    await user.click(screen.getByRole("button", { name: "Later week" }));
    const week = screen.getByRole("group", { name: "The week" });
    expect(await within(week).findByRole("button", { name: "9 am, Next one" })).toBeVisible();

    await user.click(within(week).getByRole("button", { name: "Tuesday, October 13" }));
    const day = await screen.findByRole("complementary", { name: "The day" });
    expect(day).toHaveTextContent("Tuesday 13");
    expect(day).toHaveTextContent("Next one");
  });
});

describe("the new meeting's time on its day", () => {
  const at = (hour: number, minute = 0) => new Date(2026, 9, 14, hour, minute).getTime();
  /** 13 hours across 1300 px: an hour is 100 px, from 7 am. */
  const px = (hour: number) => (hour - 7) * 100;

  function drawSlot(onSlot: (slot: { start: number; end: number }) => void) {
    const { container } = render(
      <DayRibbon
        low
        day={new Date(2026, 9, 14)}
        now={NOW.getTime()}
        hours={{ from: 7, to: 20 }}
        meetings={[]}
        slot={{ start: at(9), end: at(9, 30) }}
        onSlot={onSlot}
      />,
    );
    const track = container.querySelector<HTMLElement>(".ribbon-track");
    const slot = container.querySelector<HTMLElement>(".ribbon-slot");
    const end = container.querySelector<HTMLElement>("[data-slot-end]");
    if (!track || !slot || !end) throw new Error("no slot on its day");
    track.getBoundingClientRect = () => new DOMRect(0, 0, 1300, 40);
    return { track, slot, end };
  }

  it("pulled, keeps its length and lands on the quarter hour", () => {
    const onSlot = vi.fn();
    const { track, slot } = drawSlot(onSlot);
    fireEvent.pointerDown(slot, { button: 0, clientX: px(9) + 10 });
    fireEvent.pointerMove(track, { clientX: px(14) + 28 });
    expect(onSlot).toHaveBeenLastCalledWith({ start: at(14, 15), end: at(14, 45) });
    fireEvent.pointerUp(track);
    onSlot.mockClear();
    fireEvent.pointerMove(track, { clientX: px(16) });
    expect(onSlot).not.toHaveBeenCalled();
  });

  it("pulled by its end, only gets longer or shorter, never under a quarter hour", () => {
    const onSlot = vi.fn();
    const { track, end } = drawSlot(onSlot);
    fireEvent.pointerDown(end, { button: 0, clientX: px(9.5) });
    fireEvent.pointerMove(track, { clientX: px(11) });
    expect(onSlot).toHaveBeenLastCalledWith({ start: at(9), end: at(11) });
    fireEvent.pointerMove(track, { clientX: px(8) });
    expect(onSlot).toHaveBeenLastCalledWith({ start: at(9), end: at(9, 15) });
  });

  it("Escape while it is pulled puts its time back, and the window it is in hears nothing", () => {
    const onSlot = vi.fn();
    const heard = vi.fn();
    document.addEventListener("keydown", heard);
    const { track, slot } = drawSlot(onSlot);
    fireEvent.pointerDown(slot, { button: 0, clientX: px(9) + 10 });
    fireEvent.pointerMove(track, { clientX: px(14) + 28 });
    fireEvent.keyDown(track, { key: "Escape" });
    document.removeEventListener("keydown", heard);
    expect(onSlot).toHaveBeenLastCalledWith({ start: at(9), end: at(9, 30) });
    expect(heard).not.toHaveBeenCalled();
    onSlot.mockClear();
    fireEvent.pointerMove(track, { clientX: px(16) });
    expect(onSlot).not.toHaveBeenCalled();
  });

  it("comes to a free hour pressed, and never leaves the hours drawn", () => {
    const onSlot = vi.fn();
    const { track } = drawSlot(onSlot);
    fireEvent.pointerDown(track, { button: 0, clientX: px(12) + 25 });
    expect(onSlot).toHaveBeenLastCalledWith({ start: at(12), end: at(12, 30) });
    fireEvent.pointerMove(track, { clientX: 5000 });
    expect(onSlot).toHaveBeenLastCalledWith({ start: at(19, 30), end: at(20) });
  });

  it("in New meeting, a pull sets the times its fields say", async () => {
    const user = userEvent.setup();
    const meetings = new FakeMeetings([]);
    await openMainWindow({
      sources: { ...meetings.sources, createMeeting: async () => null },
    });
    await railTo(user, "Calendar");
    await user.click(await screen.findByRole("button", { name: "New meeting" }));
    await user.click(await screen.findByRole("button", { name: "Set the time by hand" }));
    const form = await screen.findByRole("dialog", { name: "New meeting" });
    const track = form.querySelector<HTMLElement>(".ribbon-track");
    if (!track) throw new Error("no day in the form");
    track.getBoundingClientRect = () => new DOMRect(0, 0, 1300, 40);

    fireEvent.pointerDown(track, { button: 0, clientX: px(15) + 25 });
    fireEvent.pointerUp(track);

    await waitFor(() =>
      expect(within(form).getByRole("combobox", { name: /^Starts/ })).toHaveValue("3 pm"),
    );
    expect(within(form).getByRole("combobox", { name: /^Ends/ })).toHaveValue("3:30 pm");
  });
});
