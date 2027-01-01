// Reads the engine's events ask for never stack.
import { QueryClient, QueryObserver } from "@tanstack/react-query";
import { afterEach, expect, it } from "vitest";
import type { EngineClient } from "../../src/renderer/api";
import { FINANCIAL_KEY } from "../../src/renderer/api/financial";
import { followed, followPages } from "../../src/renderer/api/followed-pages";
import { readPagesAgainOnChange } from "../../src/renderer/api/page-changes";
import { eventually } from "./eventually";

const BURST = 40;

function eventsEngine(answer: () => Promise<unknown> = async () => ({ cards: [] })) {
  const heard = new Map<string, ((event: { payload: unknown }) => void)[]>();
  const listen = (type: string, handler: (event: { payload: unknown }) => void) => {
    heard.set(type, [...(heard.get(type) ?? []), handler]);
    return () =>
      heard.set(
        type,
        (heard.get(type) ?? []).filter((h) => h !== handler),
      );
  };
  const engine = {
    state: "open",
    request: answer,
    onState: () => () => undefined,
    onProfileEvent: listen,
    on: listen,
  };
  const tell = (type: string, payload: unknown = {}) => {
    for (const handler of heard.get(type) ?? []) handler({ payload });
  };
  return { engine: engine as unknown as EngineClient, tell };
}

function heldRead() {
  const waiting: (() => void)[] = [];
  const read = {
    asked: 0,
    run: () => {
      read.asked += 1;
      return new Promise<number>((resolve) => waiting.push(() => resolve(read.asked)));
    },
    answer: async () => {
      for (const resolve of waiting.splice(0)) resolve();
      await new Promise((resolve) => setTimeout(resolve, 0));
    },
  };
  return read;
}

const clients: QueryClient[] = [];
afterEach(() => {
  for (const client of clients.splice(0)) client.clear();
});
const client = () => {
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  clients.push(queries);
  return queries;
};

it("reads the money once more, not once per event, when it changes many times during a slow read", async () => {
  const { engine, tell } = eventsEngine();
  const queries = client();
  const read = heldRead();
  const observer = new QueryObserver(queries, { queryKey: FINANCIAL_KEY, queryFn: read.run });
  const unsub = observer.subscribe(() => undefined);
  await eventually(() => expect(read.asked).toBe(1));
  await read.answer();
  const stop = readPagesAgainOnChange(engine, queries);

  tell("financial.changed");
  await eventually(() => expect(read.asked).toBe(2));
  for (let i = 0; i < BURST; i += 1) tell("financial.changed");
  await read.answer();
  await eventually(() => expect(read.asked).toBe(3));
  await read.answer();

  expect(read.asked).toBe(3);
  unsub();
  stop();
});

it("reads again after a page's own read lands when the money changes during it", async () => {
  const { engine, tell } = eventsEngine();
  const queries = client();
  const read = heldRead();
  const observer = new QueryObserver(queries, { queryKey: FINANCIAL_KEY, queryFn: read.run });
  const unsub = observer.subscribe(() => undefined);
  await eventually(() => expect(read.asked).toBe(1));
  await read.answer();
  const stop = readPagesAgainOnChange(engine, queries);
  void queries.refetchQueries({ queryKey: FINANCIAL_KEY });
  await eventually(() => expect(read.asked).toBe(2));

  for (let i = 0; i < BURST; i += 1) tell("financial.changed");
  await read.answer();
  await eventually(() => expect(read.asked).toBe(3));
  await read.answer();

  expect(read.asked).toBe(3);
  unsub();
  stop();
});

it("reads a followed page once more, not once per naming, when the engine names it during its read", async () => {
  const { engine, tell } = eventsEngine();
  const queries = client();
  const read = heldRead();
  const options = { ...followed("cards"), queryKey: ["cards-read"], queryFn: read.run };
  const observer = new QueryObserver(queries, options);
  const unsub = observer.subscribe(() => undefined);
  await eventually(() => expect(read.asked).toBe(1));
  await read.answer();
  const stop = followPages(engine, queries);

  tell("pages.changed", { pages: ["cards"] });
  await eventually(() => expect(read.asked).toBe(2));
  for (let i = 0; i < BURST; i += 1) tell("pages.changed", { pages: ["cards", "money"] });
  await read.answer();
  await eventually(() => expect(read.asked).toBe(3));
  await read.answer();

  expect(read.asked).toBe(3);
  unsub();
  stop();
});

it("stops fallback polling on a followed page while the engine socket is closed", () => {
  const listeners = new Set<(state: string) => void>();
  const { engine } = eventsEngine();
  Object.assign(engine, {
    onState: (listener: (state: string) => void) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
  });
  const queries = client();
  const stop = followPages(engine, queries);
  const options = {
    ...followed("documents", 5_000),
    queryKey: ["documents"],
    queryFn: async () => [],
  };
  const query = queries.getQueryCache().build(queries, options);

  expect(options.refetchInterval(query)).toBe(5_000);
  for (const listener of listeners) listener("reconnecting");
  expect(options.refetchInterval(query)).toBe(false);
  expect(options.staleTime()).toBe(Infinity);
  for (const listener of listeners) listener("open");
  expect(options.refetchInterval(query)).toBe(5_000);
  expect(options.staleTime()).toBeLessThan(Infinity);
  stop();
});
