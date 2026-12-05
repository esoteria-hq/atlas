// The starts made with a starter on an area page, kept only to order the starts by last use
// (FIX-SPEC-AREAS 9, A; RULINGS-AREAS S-4): records are kept with the page copy, newest first, the
// newest 200 an area, with no time limit; a record's chat is filled in when the engine opens it.
import { QueryClient } from "@tanstack/react-query";
import { atom } from "nanostores";
import { describe, expect, it, vi } from "vitest";
import {
  followChat,
  MOST_STARTED,
  noteSession,
  noteStarted,
  STARTED_HERE_KEY,
  type StartedHereSet,
  startedHereQuery,
  withStarted,
} from "../../src/renderer/app/work/started-here";

const DAY = 24 * 60 * 60 * 1000;
const T0 = Date.UTC(2026, 10, 13);

const setOf = (client: QueryClient) => client.getQueryData<StartedHereSet>(STARTED_HERE_KEY) ?? {};

describe("starts made on an area page", () => {
  it("keeps a record 30 days old, newest first", () => {
    const client = new QueryClient();
    noteStarted(
      client,
      { area: "sales", starterId: "deal-review", session: "s-old" },
      T0 - 30 * DAY,
    );
    noteStarted(client, { area: "sales", starterId: "prospecting" }, T0);
    const sales = setOf(client).sales ?? [];
    expect(sales.map((one) => one.starterId)).toEqual(["prospecting", "deal-review"]);
    expect(sales[1]?.session).toBe("s-old");
  });

  it("holds an area to its newest 200 and leaves the others alone", () => {
    let set: StartedHereSet = {};
    for (let i = 0; i < MOST_STARTED + 5; i += 1)
      set = withStarted(set, {
        id: `r${i}`,
        area: "sales",
        starterId: "prospecting",
        session: null,
        at: T0 + i,
      });
    set = withStarted(set, {
      id: "m",
      area: "marketing",
      starterId: "marketing-plan",
      session: null,
      at: T0,
    });
    expect(set.sales).toHaveLength(MOST_STARTED);
    expect(set.sales?.[0]?.id).toBe(`r${MOST_STARTED + 4}`);
    expect(set.sales?.some((one) => one.id === "r0")).toBe(false);
    expect(set.marketing).toHaveLength(1);
  });

  it("fills in the chat once the engine opens it", () => {
    const client = new QueryClient();
    const id = noteStarted(client, { area: "finance", starterId: "cash-forecast" }, T0);
    expect(setOf(client).finance?.[0]?.session).toBeNull();
    noteSession(client, id, "s-1");
    expect(setOf(client).finance?.[0]?.session).toBe("s-1");
  });

  it("follows the next chat opened, not the one already open, and then stops", () => {
    const client = new QueryClient();
    const $chat = atom<{ sessionId: string | null }>({ sessionId: "s-before" });
    const id = noteStarted(client, { area: "operations", starterId: "vendor-risk" }, T0);
    followChat(client, { $chat }, id);
    $chat.set({ sessionId: null });
    expect(setOf(client).operations?.[0]?.session).toBeNull();
    $chat.set({ sessionId: "s-new" });
    $chat.set({ sessionId: "s-later" });
    expect(setOf(client).operations?.[0]?.session).toBe("s-new");
  });

  it("gives up following after its wait", () => {
    vi.useFakeTimers();
    try {
      const client = new QueryClient();
      const $chat = atom<{ sessionId: string | null }>({ sessionId: null });
      const id = noteStarted(client, { area: "sales", starterId: "prospecting" }, T0);
      followChat(client, { $chat }, id, 1_000);
      vi.advanceTimersByTime(1_001);
      $chat.set({ sessionId: "s-late" });
      expect(setOf(client).sales?.[0]?.session).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });

  it("is kept with the page copy", () => {
    expect(startedHereQuery().meta?.kept).toBe(true);
  });

  it("pins the storage key and the record's shape", () => {
    expect(STARTED_HERE_KEY).toEqual(["started-here"]);
    const client = new QueryClient();
    const id = noteStarted(
      client,
      { area: "sales", starterId: "prospecting", session: "sess-demo-sales-1" },
      1763050000000,
    );
    const query = client.getQueryCache().find({ queryKey: STARTED_HERE_KEY });
    expect(query?.queryHash).toBe('["started-here"]');
    const record = setOf(client).sales?.[0];
    expect({ ...record, id: "started-demo-1" }).toEqual({
      id: "started-demo-1",
      area: "sales",
      starterId: "prospecting",
      session: "sess-demo-sales-1",
      at: 1763050000000,
    });
    expect(id).toBe(record?.id);
  });
});
