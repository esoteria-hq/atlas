// The Rolodex, the Calendar, What Atlas did and Routines' Coming up are read once, then only when
// the engine names them.
import { act } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import type { ChangedPage } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, settle } from "./open-main-window";

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  vi.setSystemTime(new Date(2026, 10, 10, 12));
});
// The clock goes back to real in dom-setup's clean-up, after the one fake frame that stops jsdom's
// frame timer: switched in this file first, that timer would stay on the fake clock.

const after = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));
// How long a test leaves its page: past the 5 s a read stays fresh and the calendar's 30 s between
// reads, and no longer, since Home reads again every fake second (ten minutes were 1,100 reads, 2
// to 5 s on CI's Mac).
const AWAY_MS = 60_000;

const reads = (engine: FakeEngine, method: string) =>
  engine.requests.filter((request) => request.method === method).length;

const PAGES = [
  ["rolodex", "Rolodex", "rolodex.pages"],
  ["calendar", "Calendar", "calendar.list"],
  ["trail", "What Atlas did", "trail.list"],
  ["upcoming", "Routines", "routine.upcoming"],
] as const satisfies readonly (readonly [ChangedPage, string, string])[];

async function openOn(engine: FakeEngine, place: string) {
  const window = await openMainWindow({ engine, served: { meetings: "engine" } });
  // Each click moves the fake clock on, rather than waiting for its next real 20 ms step.
  const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
  await railTo(user, place);
  await after(1_000);
  return { ...window, user };
}

it.each(PAGES)(
  "opens a page whose %s the engine follows without asking again",
  async (page, place, method) => {
    const engine = new FakeEngine();
    engine.pages.follows = [page];
    const { user } = await openOn(engine, place);
    const read = reads(engine, method);

    await railTo(user, "Home");
    await after(AWAY_MS);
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
    await after(AWAY_MS);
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
