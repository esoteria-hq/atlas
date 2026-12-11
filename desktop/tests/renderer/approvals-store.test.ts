// The approvals store's waits for set-aside cards: one per card, and none once nothing shows the
// list.
import { afterEach, expect, it, vi } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import type { EngineClient } from "../../src/renderer/api";
import { createApprovals } from "../../src/renderer/store/approvals";
import { PRICING_DRAFT } from "./fake-execution-reviews";

afterEach(() => vi.useRealTimers());

function listening() {
  const heard = new Map<string, (event: { payload: { card: ApprovalCard } }) => void>();
  const engine = {
    state: "open",
    reads: 0,
    request: async () => {
      engine.reads += 1;
      return { cards: [] as ApprovalCard[] };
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
        card: {
          ...structuredClone(PRICING_DRAFT),
          lifecycle: { status: "pending", set_aside_until: Date.now() / 1000 + seconds },
        },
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

it("recovers after an older engine returns cards without lifecycle, then reconnects to an upgraded engine", async () => {
  vi.useFakeTimers();
  let onState: ((state: string) => void) | null = null;
  let upgraded = false;
  const oldCard = {
    id: PRICING_DRAFT.id,
    kind: PRICING_DRAFT.kind,
    account: PRICING_DRAFT.account,
    place: "approvals",
    summary: PRICING_DRAFT.summary,
    heading: PRICING_DRAFT.heading,
    status: "pending",
    proposed_at: PRICING_DRAFT.proposed_at,
  } as unknown as ApprovalCard;
  const engine = {
    state: "open",
    request: async () => ({
      cards: [upgraded ? structuredClone(PRICING_DRAFT) : oldCard],
    }),
    onState: (handler: (state: string) => void) => {
      onState = handler;
      return () => undefined;
    },
    onProfileEvent: () => () => undefined,
    on: () => () => undefined,
  };
  const approvals = createApprovals(engine as unknown as EngineClient);
  const stop = approvals.$approvals.listen(() => undefined);
  await vi.advanceTimersByTimeAsync(0);

  expect(approvals.$approvals.get()).toMatchObject({
    loaded: false,
    failed: true,
    reading: false,
  });

  upgraded = true;
  (onState as ((state: string) => void) | null)?.("reconnecting");
  (onState as ((state: string) => void) | null)?.("open");
  await vi.advanceTimersByTimeAsync(0);

  expect(approvals.$approvals.get()).toMatchObject({
    loaded: true,
    failed: false,
    reading: false,
  });
  expect(approvals.$approvals.get().parts.map((part) => part.card.id)).toEqual([PRICING_DRAFT.id]);
  stop();
});

it("ignores malformed approval.update events from an older engine without poisoning refresh", async () => {
  vi.useFakeTimers();
  const { engine } = listening();
  const heard = new Map<string, (event: { payload: { card: ApprovalCard } }) => void>();
  engine.on = (event: string, handler: (event: { payload: { card: ApprovalCard } }) => void) => {
    heard.set(event, handler);
    return () => heard.delete(event);
  };
  engine.request = async () => ({ cards: [structuredClone(PRICING_DRAFT)] });
  const approvals = createApprovals(engine as unknown as EngineClient);
  const stop = approvals.$approvals.listen(() => undefined);
  await vi.advanceTimersByTimeAsync(0);

  const oldEventCard = {
    id: PRICING_DRAFT.id,
    status: "pending",
    state_revision: 99,
    proposed_at: PRICING_DRAFT.proposed_at,
  } as unknown as ApprovalCard;
  heard.get("approval.update")?.({ payload: { card: oldEventCard } });

  approvals.refresh();
  await vi.advanceTimersByTimeAsync(0);
  expect(approvals.$approvals.get()).toMatchObject({ loaded: true, failed: false });
  expect(approvals.$approvals.get().parts.map((part) => part.card.id)).toEqual([PRICING_DRAFT.id]);
  stop();
});
