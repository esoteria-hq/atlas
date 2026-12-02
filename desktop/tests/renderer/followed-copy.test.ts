// A read the page copy restored, which no page has asked for yet, as the engine names its page:
// the engine names every page it follows as the window's socket opens, often before the pages
// that read them have drawn.
import { QueryClient } from "@tanstack/react-query";
import { afterEach, expect, it, vi } from "vitest";
import { followed, followPages } from "../../src/renderer/api/followed-pages";
import { createPageCopy } from "../../src/renderer/api/page-copy";
import { EngineClient } from "../../src/shared/engine-client";
import { FakeEngine } from "./fake-engine";
import { memoryShelf } from "./memory-shelf";

const MONTH = ["meetings", 1, 2] as const;
const HELD = { calendar: "connected", meetings: [] };

const cleanups: (() => void)[] = [];
afterEach(() => {
  for (const cleanup of cleanups.splice(0)) cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

/** A shelf holding the month as a window last read it. */
async function shelfWithTheMonth() {
  const shelf = memoryShelf();
  const before = new QueryClient();
  const copy = createPageCopy(before, shelf, "me");
  await before.fetchQuery({ queryKey: MONTH, queryFn: async () => HELD, ...followed("calendar") });
  await vi.advanceTimersByTimeAsync(1_000);
  copy.stop();
  return shelf;
}

// ESO-484: the Calendar opened on "Atlas can't reach your calendar right now" for 0.3 s at every
// launch (run 2026-11-25-14-22-47-35): reading the restored month again on the engine's naming,
// with no page's read to read it by, failed.
it("keeps a restored read's copy, not a failure, each time the engine names its page", async () => {
  vi.useFakeTimers();
  const shelf = await shelfWithTheMonth();
  const fake = new FakeEngine();
  vi.stubGlobal("WebSocket", fake.WebSocket);
  const engine = new EngineClient({
    address: async () => ({ url: "ws://engine.test/ws", token: "test" }),
  });
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  await createPageCopy(queries, shelf, "me").restore();
  cleanups.push(followPages(engine, queries), () => engine.close());
  engine.start();
  await vi.advanceTimersByTimeAsync(0);

  fake.pages.changed(["calendar"]);
  await vi.advanceTimersByTimeAsync(0);
  expect(queries.getQueryState(MONTH)).toMatchObject({ status: "success", data: HELD });

  fake.pages.changed(["calendar"]);
  await vi.advanceTimersByTimeAsync(0);
  expect(queries.getQueryState(MONTH)).toMatchObject({ status: "success", data: HELD });
});
