// The approvals store's waits for set-aside cards: one per card, its latest morning, and none
// left once nothing shows the list.
import { afterEach, expect, it, vi } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import type { EngineClient } from "../../src/renderer/api";
import { createApprovals } from "../../src/renderer/store/approvals";
import { PRICING_DRAFT } from "./fake-execution-reviews";

afterEach(() => vi.useRealTimers());

/** An engine that counts its list reads and lets the test say a card changed. */
function listening() {
  const heard = new Map<string, (event: { payload: { card: ApprovalCard } }) => void>();
  const engine = {
    state: "open",
    reads: 0,
    request: async () => {
      engine.reads += 1;
      return { cards: [] };
    },
    onState: () => () => undefined,
    onProfileEvent: () => () => undefined,
    on: (event: string, handler: (event: { payload: { card: ApprovalCard } }) => void) => {
      heard.set(event, handler);
      return () => heard.delete(event);
    },
  };
  const setAsideFor = (seconds: number) =>
    heard.get("approval.update")?.({
      payload: {
        card: { ...structuredClone(PRICING_DRAFT), set_aside_until: Date.now() / 1000 + seconds },
      },
    });
  return { engine, setAsideFor };
}

it("reads the list again once, at a card's latest morning, and not after nothing shows it", async () => {
  vi.useFakeTimers();
  const { engine, setAsideFor } = listening();
  const approvals = createApprovals(engine as unknown as EngineClient);
  const stop = approvals.$approvals.listen(() => undefined);
  await vi.advanceTimersByTimeAsync(0);
  const first = engine.reads;

  setAsideFor(60);
  setAsideFor(120);
  await vi.advanceTimersByTimeAsync(62_000);
  expect(engine.reads).toBe(first);
  await vi.advanceTimersByTimeAsync(60_000);
  expect(engine.reads).toBe(first + 1);

  setAsideFor(60);
  stop();
  await vi.advanceTimersByTimeAsync(120_000);
  expect(engine.reads).toBe(first + 1);
});

// R147 (N1, checkpoint 21): a list read that fails after the first one succeeded is recorded, from
// when its failure was first seen, so Needs you can say its cards may be out of date; a read that
// succeeds clears it. Before the first read, a failure is `failed` as before (R144).
it("records a refresh that fails after the first read, from when it was first seen", async () => {
  vi.useFakeTimers();
  vi.setSystemTime(1_000_000);
  let fail = false;
  let open: ((state: string) => void) | null = null;
  const engine = {
    state: "open",
    request: async () => {
      if (fail) throw new Error("Temporary read failure.");
      return { cards: [] };
    },
    onState: (handler: (state: string) => void) => {
      open = handler;
      return () => undefined;
    },
    onProfileEvent: () => () => undefined,
    on: () => () => undefined,
  };
  const approvals = createApprovals(engine as unknown as EngineClient);
  const stop = approvals.$approvals.listen(() => undefined);
  await vi.advanceTimersByTimeAsync(0);
  expect(approvals.$approvals.get()).toMatchObject({ loaded: true, refreshFailedAt: null });

  fail = true;
  approvals.refresh();
  await vi.advanceTimersByTimeAsync(0);
  expect(approvals.$approvals.get()).toMatchObject({ loaded: true, refreshFailedAt: 1_000_000 });
  expect(approvals.$approvals.get().failed).toBeFalsy();

  // A second failure keeps the time the first was seen.
  await vi.advanceTimersByTimeAsync(3000);
  (open as ((state: string) => void) | null)?.("open");
  await vi.advanceTimersByTimeAsync(0);
  expect(approvals.$approvals.get().refreshFailedAt).toBe(1_000_000);

  fail = false;
  approvals.refresh();
  await vi.advanceTimersByTimeAsync(0);
  expect(approvals.$approvals.get().refreshFailedAt).toBeNull();
  stop();
});
