// Pages the engine follows are read once, then only when the engine says they changed.
import { act, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { eventually } from "./eventually";
import { atlasWork } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { tellEach } from "./fake-socket";
import { openMainWindow, railTo, settle, userOnTheClock } from "./open-main-window";

// The clock goes back to real in dom-setup's clean-up (`userOnTheClock`).
beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }));

const cardReads = (engine: FakeEngine) =>
  engine.requests.filter(
    (request) =>
      request.method === "execution.list" &&
      !(request.params as { set_aside?: boolean } | undefined)?.set_aside,
  ).length;

const after = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));
// How long a test leaves its page: past the 5 s a read stays fresh, and no longer, since Home
// reads the cards again every fake second (ten minutes were 600 reads, over 5 s on CI's Mac).
const AWAY_MS = 60_000;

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
  await openMainWindow({ engine });
  const user = userOnTheClock();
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
  await openMainWindow({ engine });
  const user = userOnTheClock();
  await after(1_000);
  const read = cardReads(engine);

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
    engine.pages.follows = [page, "model", "browser"];
    await openMainWindow({ engine });
    const user = userOnTheClock();
    await railTo(user, place);
    await after(1_000);
    const read = reads(engine, method);

    await railTo(user, "Home");
    await after(AWAY_MS);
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
  await openMainWindow({ engine });
  const user = userOnTheClock();
  await railTo(user, "Routines");
  await after(1_000);
  const read = reads(engine, "routine.list");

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
  await openMainWindow({ engine });
  const user = userOnTheClock();
  await railTo(user, "Routines");
  await after(1_000);
  const read = reads(engine, "routine.list");

  await after(6 * 60_000);

  expect(reads(engine, "routine.list")).toBeGreaterThan(read);
});

const moneyChanged = (engine: FakeEngine) =>
  act(() => tellEach(engine.sockets, { type: "financial.changed", payload: { revision: 2 } }));

const MONEY_READS = ["execution.list", "routine.list", "trail.list", "financial.summary"] as const;
const readsOf = (engine: FakeEngine) => MONEY_READS.map((method) => reads(engine, method));

it("doesn't read a followed page again when money changes: the engine names it itself", async () => {
  const engine = new FakeEngine();
  engine.pages.follows = ["cards", "routines", "trail", "money"];
  await openMainWindow({ engine });
  const user = userOnTheClock();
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

it("does not refetch an unmounted followed page on pages.changed until the user opens it", async () => {
  const engine = new FakeEngine();
  engine.pages.follows = ["rolodex"];
  await openMainWindow({ engine });
  const user = userOnTheClock();
  await railTo(user, "Rolodex");
  await after(1_000);
  await railTo(user, "Home");
  const read = reads(engine, "rolodex.pages");

  engine.pages.changed(["rolodex"]);
  await after(1_000);
  expect(reads(engine, "rolodex.pages")).toBe(read);

  await railTo(user, "Rolodex");
  await eventually(() => expect(reads(engine, "rolodex.pages")).toBe(read + 1));
});
