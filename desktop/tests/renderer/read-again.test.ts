// Reads the engine's events ask for never stack: a burst of events while a read goes reads once
// more after it lands (live 2026-11-11: 33-52 financial.changed in 15-30 s each started another
// 2 s read of Needs you's cards, and the engine's other reads went from 2 ms to seconds).
import { QueryClient } from "@tanstack/react-query";
import { afterEach, expect, it } from "vitest";
import type { EngineClient } from "../../src/renderer/api";
import { FINANCIAL_KEY } from "../../src/renderer/api/financial";
import { followed, followPages } from "../../src/renderer/api/followed-pages";
import { readPagesAgainOnChange } from "../../src/renderer/api/page-changes";
import { createApprovals } from "../../src/renderer/store/approvals";
import { eventually } from "./eventually";

const BURST = 40;

/** An engine whose events the test sends, as it sends them to the window's socket. */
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

/** A read that answers only when the test lets it, counting how often it was asked. */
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
  const first = queries.fetchQuery({ queryKey: FINANCIAL_KEY, queryFn: read.run });
  await read.answer();
  await first;
  const stop = readPagesAgainOnChange(engine, queries);

  tell("financial.changed");
  await eventually(() => expect(read.asked).toBe(2));
  for (let i = 0; i < BURST; i += 1) tell("financial.changed");
  await read.answer();
  await eventually(() => expect(read.asked).toBe(3));
  await read.answer();

  expect(read.asked).toBe(3);
  stop();
});

it("reads again after a page's own read lands when the money changes during it", async () => {
  const { engine, tell } = eventsEngine();
  const queries = client();
  const read = heldRead();
  const first = queries.fetchQuery({ queryKey: FINANCIAL_KEY, queryFn: read.run });
  await read.answer();
  await first;
  const stop = readPagesAgainOnChange(engine, queries);
  void queries.refetchQueries({ queryKey: FINANCIAL_KEY });
  await eventually(() => expect(read.asked).toBe(2));

  for (let i = 0; i < BURST; i += 1) tell("financial.changed");
  await read.answer();
  await eventually(() => expect(read.asked).toBe(3));
  await read.answer();

  expect(read.asked).toBe(3);
  stop();
});

it("reads a followed page once more, not once per naming, when the engine names it during its read", async () => {
  const { engine, tell } = eventsEngine();
  const queries = client();
  const read = heldRead();
  const options = { ...followed("cards"), queryKey: ["cards-read"], queryFn: read.run };
  const first = queries.fetchQuery(options);
  await read.answer();
  await first;
  const stop = followPages(engine, queries);

  tell("pages.changed", { pages: ["cards"] });
  await eventually(() => expect(read.asked).toBe(2));
  for (let i = 0; i < BURST; i += 1) tell("pages.changed", { pages: ["cards", "money"] });
  await read.answer();
  await eventually(() => expect(read.asked).toBe(3));
  await read.answer();

  expect(read.asked).toBe(3);
  stop();
});

it("reads Needs you's cards once more, not once per event, when money changes during a slow read", async () => {
  const read = heldRead();
  const { engine, tell } = eventsEngine(() => read.run().then(() => ({ cards: [] })));
  const approvals = createApprovals(engine);
  const stop = approvals.$approvals.listen(() => undefined);
  await eventually(() => expect(read.asked).toBe(1));

  for (let i = 0; i < BURST; i += 1) tell("financial.changed");
  await read.answer();
  await eventually(() => expect(read.asked).toBe(2));
  await read.answer();

  expect(read.asked).toBe(2);
  stop();
});

// ESO-484 (review): a change to a read the page copy restored, before its page asked for it, was
// skipped, so it stood as fresh as it was restored.
it("marks a restored read no page has asked for stale when its page changes", async () => {
  const { engine, tell } = eventsEngine();
  const queries = client();
  queries.setQueryDefaults(["cards-restored"], { meta: { pages: ["cards"] } });
  queries.setQueryData(["cards-restored"], { cards: [] });
  const restored = () => queries.getQueryCache().find({ queryKey: ["cards-restored"] });
  const stop = followPages(engine, queries);

  // The first naming, then a change once the engine follows the page.
  for (let naming = 0; naming < 2; naming += 1) {
    restored()?.setState({ isInvalidated: false });
    tell("pages.changed", { pages: ["cards"] });
    await eventually(() => expect(restored()?.state.isInvalidated).toBe(true));
  }
  stop();
});
