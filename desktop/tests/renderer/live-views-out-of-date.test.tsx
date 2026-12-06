// Each view that follows live work keeps what it last read while its reads fail, and says it may
// be out of date once they keep failing (components/out-of-date.tsx); the next good read takes the
// note away.
import { act, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { RpcMethod } from "../../src/contract/generated";
import { eventually } from "./eventually";
import type { Handler } from "./fake-approval-cards-engine";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";

const pass = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));
const note = () => screen.queryByRole("status", { name: "Out of date" });

/** Makes every read of `method` fail until the call it returns puts it back. */
function failing<M extends RpcMethod>(engine: FakeEngine, method: M): () => void {
  const handlers = engine.handlers as { [K in RpcMethod]: Handler<K> };
  const good = handlers[method];
  const refused: Handler<M> = (_params, { refuse }) =>
    refuse({ code: -32603, message: "Temporary read failure." });
  handlers[method] = refused;
  return () => {
    handlers[method] = good;
  };
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
});
afterEach(() => vi.useRealTimers());

it("Routines' watching line says it may be out of date once its reads keep failing", async () => {
  const engine = new FakeEngine();
  engine.handlers["source.list"] = (_params, { answer }) =>
    answer({
      catalogue: [{ provider: "google", transport: "push", reason: "", products: ["Gmail"] }],
      connections: [
        {
          connection_id: "google",
          provider: "google",
          product: "Gmail",
          state: "monitoring",
          reason: "",
        },
      ],
    });
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Routines");
  await screen.findByText(/^Watching Google: Gmail/);
  const back = failing(engine, "source.list");
  await pass(30_000);
  expect(note()).not.toBeInTheDocument();
  await pass(20_000);
  await eventually(() => expect(note()).toBeInTheDocument());
  expect(screen.getByText(/^Watching Google: Gmail/)).toBeInTheDocument();
  back();
  await pass(16_000);
  await eventually(() => expect(note()).not.toBeInTheDocument());
});
