// A decision whose answer never came while the connection stayed open: the card says it is
// waiting to confirm, and settles once the engine says how the decision went.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { EngineClient } from "../../src/shared/engine-client";
import { NOT_SENT } from "../../src/shared/reach";
import { cardDecisions } from "../../src/renderer/store/chat-cards";
import type { CardPart } from "../../src/renderer/store/chat-transcript";
import { QUOTE_CARD } from "./fake-quotes";
import { FakeSocket, type SocketPeer } from "./fake-socket";

const WAITING = /^Waiting to confirm/;

let client: EngineClient;
/** The card as the engine has it once it has done the decision; null until then. */
let decided: ApprovalCard | null;
/** What the card shows, as the decision changed it. */
let shown: Partial<CardPart>;
/** The engine turns every new socket away, as one that is down does. */
let down: boolean;
/** The sockets the client opened, newest last. */
let sockets: FakeSocket[];

beforeEach(async () => {
  vi.useFakeTimers();
  decided = null;
  shown = {};
  down = false;
  sockets = [];
  const peer: SocketPeer = {
    get refusing() {
      return down;
    },
    receive(connection, request) {
      if (request.method === "ping")
        connection.deliver({ jsonrpc: "2.0", id: request.id, result: {} });
      // The engine is slow to decide: its answer comes after the request has given up.
      if (request.method === "approval.decision_status")
        connection.deliver({ jsonrpc: "2.0", id: request.id, result: { card: decided } });
    },
    forget() {},
  };
  vi.stubGlobal(
    "WebSocket",
    class extends FakeSocket {
      constructor(url: string, protocols?: string | string[]) {
        super(url, protocols, peer);
        sockets.push(this);
      }
    },
  );
  client = new EngineClient({
    address: async () => ({ url: "ws://engine.test/ws", token: "test" }),
  });
  client.start();
  await vi.advanceTimersByTimeAsync(0);
});

afterEach(() => {
  client.close();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

it("stops waiting to confirm once the engine has the decision, the connection open throughout", async () => {
  const decide = cardDecisions(client, {
    updateCard: (_id, change) => {
      shown = { ...shown, ...change };
    },
  });
  void decide(QUOTE_CARD.id, "approve", "pressed");
  await vi.advanceTimersByTimeAsync(30_000);
  expect(client.state).toBe("open");
  expect(shown.problem).toMatch(WAITING);

  decided = { ...QUOTE_CARD, status: "sending" };
  await vi.advanceTimersByTimeAsync(10_000);

  expect(shown.problem).toBeNull();
  expect(shown.card?.status).toBe("sending");
});

const decideOn = () =>
  cardDecisions(client, {
    updateCard: (_id, change) => {
      shown = { ...shown, ...change };
    },
  });

// Walk of PR #310 (verify run 2026-11-13-06-16-14-21): Not now pressed while Atlas couldn't be
// reached read "Waiting to confirm…", and still did 2.5 minutes after Atlas was back, though the
// engine never had the decision.
it("a press made while Atlas can't be reached says so at once: it never left, so nothing waits", async () => {
  down = true;
  sockets.at(-1)?.lose();
  await vi.advanceTimersByTimeAsync(0);
  expect(client.state).not.toBe("open");

  await decideOn()(QUOTE_CARD.id, "dismiss", "pressed");

  expect(shown.deciding).toBe(false);
  expect(shown.problem).toBe("Atlas couldn't be reached, so nothing was done.");
  // The pill says the same shared sentence for its own press that never left (compose-out-of-reach).
  expect(shown.problem).toBe(NOT_SENT);
  expect(shown.problem).not.toMatch(WAITING);
});

it("a decision the engine never got, as it says once connected again, stops waiting to confirm", async () => {
  // The decision goes, and the connection drops before any answer: it may have landed.
  const pressed = decideOn()(QUOTE_CARD.id, "approve", "pressed");
  await vi.advanceTimersByTimeAsync(0);
  down = true;
  sockets.at(-1)?.lose();
  await pressed;
  expect(shown.problem).toMatch(WAITING);

  // Back: the engine answers that it has no such decision.
  down = false;
  await vi.advanceTimersByTimeAsync(60_000);
  expect(client.state).toBe("open");

  expect(shown.problem).not.toMatch(WAITING);
  expect(shown.problem).toMatch(/didn't reach Atlas/);
  expect(shown.deciding).toBe(false);
});
