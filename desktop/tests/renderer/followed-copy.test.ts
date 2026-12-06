// A read the page copy restored keeps its copy, not a failure, when the engine names its page
// first.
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

async function shelfWithTheMonth() {
  const shelf = memoryShelf();
  const before = new QueryClient();
  const copy = createPageCopy(before, shelf, "me");
  await before.fetchQuery({ queryKey: MONTH, queryFn: async () => HELD, ...followed("calendar") });
  await vi.advanceTimersByTimeAsync(1_000);
  copy.stop();
  return shelf;
}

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
