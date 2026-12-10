// A decision whose answer never came: the card says it is waiting to confirm, and settles once
// told.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { EngineClient } from "../../src/shared/engine-client";
import { NOT_SENT } from "../../src/shared/reach";
import { cardDecisions } from "../../src/renderer/store/chat-cards";
import type { CardPart } from "../../src/renderer/store/chat-transcript";
import { FakeSocket, type SocketPeer } from "./fake-socket";

const TEST_CARD: ApprovalCard = {
  id: "card-1",
  session_id: "session-1",
  kind: "credits.spend",
  account: "Apollo",
  summary: "Reveal 25 work emails in Apollo",
  status: "pending",
  lifecycle: { status: "pending" },
  edited: false,
  body: {
    kind: "credits.spend",
    spend: {
      app: "Apollo",
      action: "Get work emails",
      prospect_list: "RevOps leads",
      count: 25,
      most: 25,
      unit: "people",
      credits_each: 1,
      estimated_credits: 25,
      balance: 400,
      left_out: 0,
      warnings: [],
      outcome: null,
    },
  },
  proposed_at: 1_700_000_000,
  click_only: true,
  yes_word: "Spend credits",
  no_word: "Dismiss",
  place: "approvals",
  category: "answer",
};

const WAITING = /^Waiting to confirm/;

let client: EngineClient;
let decided: ApprovalCard | null;
let shown: Partial<CardPart>;
let down: boolean;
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
  void decide(TEST_CARD.id, "approve", "pressed");
  await vi.advanceTimersByTimeAsync(30_000);
  expect(client.state).toBe("open");
  expect(shown.problem).toMatch(WAITING);

  decided = { ...TEST_CARD, status: "sending", lifecycle: { status: "sending" } };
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

it("a press made while Atlas can't be reached says so at once: it never left, so nothing waits", async () => {
  down = true;
  sockets.at(-1)?.lose();
  await vi.advanceTimersByTimeAsync(0);
  expect(client.state).not.toBe("open");

  await decideOn()(TEST_CARD.id, "dismiss", "pressed");

  expect(shown.deciding).toBe(false);
  expect(shown.problem).toBe("Atlas couldn't be reached, so nothing was done.");
  expect(shown.problem).toBe(NOT_SENT);
  expect(shown.problem).not.toMatch(WAITING);
});

it("a decision the engine never got, as it says once connected again, stops waiting to confirm", async () => {
  const pressed = decideOn()(TEST_CARD.id, "approve", "pressed");
  await vi.advanceTimersByTimeAsync(0);
  down = true;
  sockets.at(-1)?.lose();
  await pressed;
  expect(shown.problem).toMatch(WAITING);

  down = false;
  await vi.advanceTimersByTimeAsync(60_000);
  expect(client.state).toBe("open");

  expect(shown.problem).not.toMatch(WAITING);
  expect(shown.problem).toMatch(/didn't reach Atlas/);
  expect(shown.deciding).toBe(false);
});
