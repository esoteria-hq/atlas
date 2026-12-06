// The Rolodex, the Calendar, What Atlas did (with Home's Results, read from the same Trail) and
// Routines' Coming up are pages the engine follows (pages.changed): read once, then only when the
// engine names them, so opening one never asks again and nothing reads them on a timer. An engine
// from before it named them leaves them read as they always were.
import { act } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { ChangedPage } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, settle } from "./open-main-window";

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  // Mid-month, so the minutes a test lets pass never carry this month into the next.
  vi.setSystemTime(new Date(2026, 10, 10, 12));
});
afterEach(() => vi.useRealTimers());

/** Lets `ms` of the window's time pass. */
const after = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

const reads = (engine: FakeEngine, method: string) =>
  engine.requests.filter((request) => request.method === method).length;

const PAGES = [
  ["rolodex", "Rolodex", "rolodex.pages"],
  ["calendar", "Calendar", "calendar.list"],
  ["trail", "What Atlas did", "trail.list"],
  ["upcoming", "Routines", "routine.upcoming"],
] as const satisfies readonly (readonly [ChangedPage, string, string])[];

/** A window open on `place` and every read it asks for on opening, done. */
async function openOn(engine: FakeEngine, place: string) {
  const window = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(window.user, place);
  await after(1_000);
  return window;
}

it.each(PAGES)(
  "opens a page whose %s the engine follows without asking again",
  async (page, place, method) => {
    const engine = new FakeEngine();
    engine.pages.follows = [page];
    const { user } = await openOn(engine, place);
    const read = reads(engine, method);

    await railTo(user, "Home");
    await after(10 * 60_000);
    await railTo(user, place);
    await settle();

    expect(reads(engine, method)).toBe(read);
  },
);

it.each(PAGES)("reads the %s again once the engine names it", async (page, place, method) => {
  const engine = new FakeEngine();
  engine.pages.follows = [page];
  await openOn(engine, place);
  const read = reads(engine, method);

  engine.pages.changed([page]);
  await after(1_000);

  expect(reads(engine, method)).toBeGreaterThan(read);
});

it.each(PAGES)(
  "opens the %s page asking again from an engine that doesn't follow it",
  async (_page, place, method) => {
    const engine = new FakeEngine();
    const { user } = await openOn(engine, place);
    const read = reads(engine, method);

    await railTo(user, "Home");
    await after(10 * 60_000);
    await railTo(user, place);
    await after(1_000);

    expect(reads(engine, method)).toBeGreaterThan(read);
  },
);

it("doesn't read the calendar every 30 seconds once the engine follows it", async () => {
  const engine = new FakeEngine();
  engine.pages.follows = ["calendar"];
  await openOn(engine, "Calendar");
  const read = reads(engine, "calendar.list");

  await after(5 * 60_000);

  expect(reads(engine, "calendar.list")).toBe(read);
});

it("reads the calendar every 30 seconds from an engine that doesn't follow it", async () => {
  const engine = new FakeEngine();
  await openOn(engine, "Calendar");
  const read = reads(engine, "calendar.list");

  await after(5 * 60_000);

  expect(reads(engine, "calendar.list")).toBeGreaterThanOrEqual(read + 5);
});

it("reads Home's Results again once the engine names What Atlas did", async () => {
  const engine = new FakeEngine();
  engine.pages.follows = ["trail"];
  await openOn(engine, "Home");
  const results = () =>
    engine.requests.filter(
      (request) =>
        request.method === "trail.list" &&
        (request.params as { unseen_results?: boolean } | undefined)?.unseen_results,
    ).length;
  const read = results();

  engine.pages.changed(["trail"]);
  await after(1_000);

  expect(results()).toBeGreaterThan(read);
});
