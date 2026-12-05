// Pages the engine follows (pages.changed) are read once and then only when the engine says they
// changed: no read on a timer and none each time the page opens, so switching pages never waits on
// the engine. An engine from before pages.changed never names a page, and its pages are read as
// they always were.
import { act, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { eventually } from "./eventually";
import { atlasWork } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { tellEach } from "./fake-socket";
import { openMainWindow, railTo, settle } from "./open-main-window";

beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }));
afterEach(() => vi.useRealTimers());

/** How often the window read the cards (Needs you's set-aside list is a read of its own). */
const cardReads = (engine: FakeEngine) =>
  engine.requests.filter(
    (request) =>
      request.method === "execution.list" &&
      !(request.params as { set_aside?: boolean } | undefined)?.set_aside,
  ).length;

/** Lets `ms` of the window's time pass. */
const after = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

it("doesn't read the cards on a timer once the engine says it follows them", async () => {
  const engine = new FakeEngine();
  engine.pages.follows = ["cards", "documents"];
  await openMainWindow({ engine });
  await after(1_000);
  const read = cardReads(engine);

  await after(10_000);

  expect(cardReads(engine)).toBe(read);
});

it("reads the cards every second from an engine that doesn't follow them", async () => {
  const engine = new FakeEngine();
  await openMainWindow({ engine });
  await after(1_000);
  const read = cardReads(engine);

  await after(10_000);

  expect(cardReads(engine)).toBeGreaterThanOrEqual(read + 5);
});

it("shows a new card once the engine says the cards changed", async () => {
  const engine = new FakeEngine();
  engine.pages.follows = ["cards"];
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Needs you");

  atlasWork(
    engine,
    "renewal",
    { title: "Acme's renewal date", communication: "Acme renews on 14 March." },
    { status: "waiting", wait_reason: "question" },
  );
  engine.pages.changed(["cards"]);

  expect(await screen.findByText("Acme's renewal date")).toBeInTheDocument();
});

it("opens a followed page without asking the engine again", async () => {
  const engine = new FakeEngine();
  engine.pages.follows = ["cards"];
  const { user } = await openMainWindow({ engine });
  await after(1_000);
  const read = cardReads(engine);

  // Long past the five seconds a page's read is otherwise trusted.
  await after(60_000);
  await railTo(user, "Needs you");
  await railTo(user, "Home");
  await settle();

  expect(cardReads(engine)).toBe(read);
});

it("reads the followed pages once again after the connection comes back", async () => {
  const engine = new FakeEngine();
  engine.pages.follows = ["cards"];
  await openMainWindow({ engine });
  await after(1_000);
  const read = cardReads(engine);

  engine.drop();
  await eventually(async () => {
    // eslint-disable-next-line tests/wait-reads-at-once -- moves the fake clock on until the socket is back
    await after(1_000);
    expect(engine.sockets.length).toBe(2);
  });
  await after(1_000);

  expect(cardReads(engine)).toBe(read + 1);
});

const reads = (engine: FakeEngine, method: string) =>
  engine.requests.filter((request) => request.method === method).length;

it.each([["connections", "Connectors", "connector.list"]] as const)(
  "opens a page whose %s the engine follows without asking again",
  async (page, place, method) => {
    const engine = new FakeEngine();
    // The top bar's health line reads the connections too, and rests on the model and browser
    // pages as well.
    engine.pages.follows = [page, "model", "browser"];
    const { user } = await openMainWindow({ engine });
    await railTo(user, place);
    await after(1_000);
    const read = reads(engine, method);

    await railTo(user, "Home");
    await after(10 * 60_000);
    await railTo(user, place);
    await settle();

    expect(reads(engine, method)).toBe(read);
  },
);

it("doesn't read the month's money on a timer once the engine follows it", async () => {
  const engine = new FakeEngine();
  engine.pages.follows = ["money"];
  await openMainWindow({ engine });
  await after(1_000);
  const read = reads(engine, "financial.summary");

  await after(5 * 60_000);

  expect(reads(engine, "financial.summary")).toBe(read);
});

it("reads the routines only when the engine names them once it follows them, a run going too", async () => {
  const engine = new FakeEngine();
  engine.pages.follows = ["routines"];
  const at = Date.now() / 1000;
  engine.routines.set("digest", {
    skipped: [],
    id: "digest",
    name: "Weekday unread mail digest",
    instruction: "Go through the unread mail.",
    trigger: { kind: "schedule", cron: "0 9 * * 1-5" },
    timezone: "UTC",
    enabled: true,
    next_at: 1800000000,
    runs: [
      {
        steps: [],
        id: "going",
        session_id: "going-session",
        instruction: "Go through the unread mail.",
        parent_id: null,
        status: "running",
        wait_reason: null,
        result: "",
        stop_requested: false,
        iterations: 1,
        spent_usd: 0,
        created_at: at,
        updated_at: at,
      },
    ],
  });
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Routines");
  await after(1_000);
  const read = reads(engine, "routine.list");

  // Long past the run's own look every few seconds, and the page opened again.
  await after(60_000);
  await railTo(user, "Home");
  await railTo(user, "Routines");
  await settle();
  expect(reads(engine, "routine.list")).toBe(read);

  engine.pages.changed(["routines"]);
  await eventually(() => expect(reads(engine, "routine.list")).toBe(read + 1));
});

it("reads the routines on its timer from an engine that doesn't follow them", async () => {
  const engine = new FakeEngine();
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Routines");
  await after(1_000);
  const read = reads(engine, "routine.list");

  await after(6 * 60_000);

  expect(reads(engine, "routine.list")).toBeGreaterThan(read);
});

/** The engine says money changed, as it does once for each card it researched (live 2026-11-10:
 * about one a second). */
const moneyChanged = (engine: FakeEngine) =>
  act(() => tellEach(engine.sockets, { type: "financial.changed", payload: { revision: 2 } }));

/** Each read a change of money re-read before the engine followed the pages it shows. */
const MONEY_READS = ["execution.list", "routine.list", "trail.list", "financial.summary"] as const;
const readsOf = (engine: FakeEngine) => MONEY_READS.map((method) => reads(engine, method));

it("doesn't read a followed page again when money changes: the engine names it itself", async () => {
  const engine = new FakeEngine();
  engine.pages.follows = ["cards", "routines", "trail", "money"];
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Routines");
  await railTo(user, "Home");
  await after(1_000);
  const read = readsOf(engine);

  for (let i = 0; i < 3; i += 1) await moneyChanged(engine);
  await settle();

  expect(readsOf(engine)).toEqual(read);
});

it("reads the pages again when money changes, from an engine that doesn't follow them", async () => {
  const engine = new FakeEngine();
  await openMainWindow({ engine });
  await after(1_000);
  const read = reads(engine, "trail.list");

  await moneyChanged(engine);

  await eventually(() => expect(reads(engine, "trail.list")).toBeGreaterThan(read));
});
