// Home's clock pulled along the day: what its face says at each hour, the meeting it finds there,
// the world lit by that hour, and the way back to now.
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { CalendarMeeting } from "../../src/renderer/api/meetings";
import { faceAt, hourOf } from "../../src/renderer/app/home/HomeClock";
import { $hourOff } from "../../src/renderer/store/hour-off";
import { FakeEngine } from "./fake-engine";
import { FakeMeetings } from "./fake-meetings";
import { openMainWindow } from "./open-main-window";

describe("the hour a face says", () => {
  it("counts from midnight, with 12 am as 0 and 12 pm as 12", () => {
    expect(hourOf({ clock: "12", half: " am" })).toBe(0);
    expect(hourOf({ clock: "12:30", half: " am" })).toBe(0.5);
    expect(hourOf({ clock: "11:45", half: " am" })).toBe(11.75);
    expect(hourOf({ clock: "12", half: " pm" })).toBe(12);
    expect(hourOf({ clock: "6:15", half: " pm" })).toBe(18.25);
  });
});

describe("the face at an hour", () => {
  it("says midnight as 12 am and midday as 12 pm", () => {
    expect(faceAt(0)).toEqual({ clock: "12:00", half: "am" });
    expect(faceAt(11.5)).toEqual({ clock: "11:30", half: "am" });
    expect(faceAt(12)).toEqual({ clock: "12:00", half: "pm" });
    expect(faceAt(23.5)).toEqual({ clock: "11:30", half: "pm" });
  });

  it("wraps past midnight, either way", () => {
    expect(faceAt(24)).toEqual({ clock: "12:00", half: "am" });
    expect(faceAt(25.5)).toEqual({ clock: "1:30", half: "am" });
    expect(faceAt(-1)).toEqual({ clock: "11:00", half: "pm" });
    expect(faceAt(23.99)).toEqual({ clock: "12:00", half: "am" });
  });

  it("goes in steps of five minutes", () => {
    expect(faceAt(9 + 2 / 60).clock).toBe("9:00");
    expect(faceAt(9 + 3 / 60).clock).toBe("9:05");
    expect(faceAt(9 + 58 / 60).clock).toBe("10:00");
    for (let minute = 0; minute < 24 * 60; minute++)
      expect(Number(faceAt(minute / 60).clock.split(":")[1]) % 5).toBe(0);
  });

  it("reads back as the hour it was given", () => {
    for (let hour = 0; hour < 24; hour += 0.25) expect(hourOf(faceAt(hour))).toBe(hour);
  });
});

const HOUR_PX = 26;
const meeting = (id: string, title: string, start: string): CalendarMeeting => ({
  id,
  title,
  start,
  end: new Date(Date.parse(start) + 30 * 60_000).toISOString(),
  attendees: ["priya@acme.com"],
  brief: { state: "absent" },
});

describe("pulling the clock", () => {
  let held: Set<number>;
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    // jsdom captures no pointer.
    held = new Set();
    vi.spyOn(Element.prototype, "hasPointerCapture").mockImplementation((id) => held.has(id));
    Element.prototype.setPointerCapture = (id) => void held.add(id);
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
    Reflect.deleteProperty(Element.prototype, "setPointerCapture");
    $hourOff.set(0);
  });

  const part = (name: string) => {
    const found = document.querySelector<HTMLElement>(`.home-clock [data-${name}]`);
    if (!found) throw new Error(`no ${name}`);
    return found;
  };
  const says = () => [part("day"), part("clock"), part("half")].map((p) => p.textContent?.trim());
  const take = (at: number, button = 0) =>
    fireEvent.pointerDown(part("clock"), { button, pointerId: 1, clientX: at });
  const pullTo = (at: number) =>
    fireEvent.pointerMove(part("clock"), { pointerId: 1, clientX: at });
  const letGo = () => {
    held.clear();
    fireEvent.pointerUp(part("clock"), { pointerId: 1 });
  };

  async function openAt(now: string, meetings: CalendarMeeting[], zone?: string) {
    vi.setSystemTime(new Date(now));
    const day = new FakeMeetings(meetings);
    const engine = new FakeEngine();
    // A user with a chat is past their first visit, whose greeting has no clock.
    engine.seed("acme", [["rep", "Draft the renewal"]], "Acme");
    await openMainWindow({
      engine,
      served: { meetings: "engine" },
      sources: {
        ...day.sources,
        ...(zone ? { timeZone: async () => ({ name: zone, from: null }) } : {}),
      },
    });
    await screen.findByRole("heading", { level: 1, name: /Ready/ });
    for (const { title } of meetings)
      await screen.findByRole("button", { name: RegExp(`m ${title}$`) });
  }

  it("shows the meeting at that hour and lights the world by it, and let go comes back to now", async () => {
    await openAt("2026-12-07T09:00:00", [
      meeting("acme", "Acme pilot review", new Date("2026-12-07T14:00:00").toISOString()),
    ]);
    expect(says()).toEqual(["Monday", "9:00", "am"]);
    expect($hourOff.get()).toBe(0);

    take(400);
    pullTo(400 + HOUR_PX);
    expect(says()).toEqual(["Free", "10:00", "am"]);
    pullTo(400 + 5 * HOUR_PX);
    expect(says()).toEqual(["Acme pilot review", "2:00", "pm"]);
    expect($hourOff.get()).toBeCloseTo(5);
    pullTo(400 + 5.5 * HOUR_PX);
    expect(says()).toEqual(["Free", "2:30", "pm"]);
    // The heading's name stays the greeting while the face moves.
    expect(screen.getByRole("heading", { level: 1, name: /^Monday 9 am · Ready/ })).toBeVisible();

    letGo();
    await waitFor(() => expect(says()).toEqual(["Monday", "9:00", "am"]));
    expect($hourOff.get()).toBe(0);
    pullTo(400 + 5 * HOUR_PX);
    expect(says()).toEqual(["Monday", "9:00", "am"]);
  });

  it("stops at the day's two midnights", async () => {
    await openAt("2026-12-07T09:00:00", []);
    take(400);
    pullTo(-4_000);
    expect(says().slice(1)).toEqual(["12:00", "am"]);
    expect($hourOff.get()).toBeCloseTo(-9);
    pullTo(4_000);
    expect(says().slice(1)).toEqual(["12:00", "am"]);
    expect($hourOff.get()).toBeCloseTo(15);
  });

  it("is taken by the main button alone", async () => {
    await openAt("2026-12-07T09:00:00", []);
    take(400, 2);
    pullTo(400 + HOUR_PX);
    expect(says()).toEqual(["Monday", "9:00", "am"]);
  });

  it("finds a meeting on the user's own clock, not this computer's", async () => {
    // 8 pm on Sunday in Honolulu; the meeting is at 10 pm there.
    await openAt(
      "2026-12-07T06:00:00Z",
      [meeting("acme", "Acme pilot review", "2026-12-07T08:00:00Z")],
      "Pacific/Honolulu",
    );
    await waitFor(() => expect(says()).toEqual(["Sunday", "8:00", "pm"]));
    const atRest = $hourOff.get();
    take(400);
    pullTo(400 + 2 * HOUR_PX);
    expect(says()).toEqual(["Acme pilot review", "10:00", "pm"]);
    expect($hourOff.get()).toBeCloseTo(atRest + 2);
  });
});
