// Compose's engine through the public WebSocket client: durable restoration after lost replay
// history, and a card decided, changed in words or given a figure from the capsule.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type {
  RpcRequest,
  RpcMethod,
  RpcMethods,
  SessionEvent,
  TaskView,
} from "../../src/contract/generated";
import { composeEngine } from "../../src/main/compose/engine";
import { EngineClient, NotSentError } from "../../src/shared/engine-client";
import { FakeSocket, type SocketPeer } from "../renderer/fake-socket";
import { draftedCard } from "./compose-harness";

class Peer implements SocketPeer {
  readonly refusing = false;
  readonly sockets: FakeSocket[] = [];
  epoch = "before";
  refuseListOnce = false;
  /** Each approval.decide's params, in order. */
  readonly decided: unknown[] = [];
  /** Each approval.revise's and approval.value's params, in order. */
  readonly changed: unknown[] = [];
  task: TaskView = {
    id: "task",
    session_id: "compose",
    instruction: "Draft the reply",
    parent_id: null,
    superseded: false,
    status: "waiting",
    wait_reason: "answer",
    result: "Which date?",
    stop_requested: false,
    iterations: 0,
    reserved_usd: 0,
    spent_usd: 0,
    created_at: 1,
    updated_at: 1,
    checkpoint: "",
    checkpoint_generation: 0,
    steps: [],
  };
  forget(): void {}
  receive(socket: FakeSocket, request: RpcRequest): void {
    const answer = (result: RpcMethods[RpcMethod]["result"]) =>
      socket.deliver({ jsonrpc: "2.0", id: request.id, result });
    switch (request.method) {
      case "compose.submit":
        answer({
          status: "streaming",
          message_id: 1,
          session_id: "compose",
          epoch: this.epoch,
          latest_seq: 0,
        });
        break;
      case "session.events.since":
        answer({ events: [], truncated: true, epoch: this.epoch, latest_seq: 2 });
        break;
      case "session.resume":
        answer({ session_id: "compose", epoch: this.epoch, latest_seq: 2, running: false });
        break;
      case "task.list":
        if (this.refuseListOnce) {
          this.refuseListOnce = false;
          socket.deliver({
            jsonrpc: "2.0",
            id: request.id,
            error: { code: -32603, message: "Try again" },
          });
        } else answer({ tasks: [this.task] });
        break;
      case "approval.decide":
        this.decided.push(request.params);
        answer({ card: draftedCard({ status: "sending" }) });
        break;
      case "approval.revise":
      case "approval.value":
        this.changed.push(request.params);
        answer({ card: draftedCard({ edited: request.method === "approval.revise" }) });
        break;
      case "task.questions":
        answer({
          questions: [
            {
              question: "Which date?",
              options: ["Thursday", "Friday"],
              answer_kind: "choice",
              presentation: "question",
            },
          ],
        });
        break;
      default:
        answer({});
    }
  }
}

const settle = () => vi.advanceTimersByTimeAsync(0);
let client: EngineClient;
beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  client.close();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

async function accepted(peer: Peer, events: SessionEvent[]): Promise<void> {
  vi.stubGlobal(
    "WebSocket",
    class extends FakeSocket {
      constructor(url: string, protocols?: string | string[]) {
        super(url, protocols, peer);
        peer.sockets.push(this);
      }
    },
  );
  client = new EngineClient({ address: async () => ({ url: "ws://atlas/ws", token: "test" }) });
  const engine = composeEngine(client);
  engine.onEvent((event) => events.push(event));
  client.start();
  await settle();
  await engine.submit("Draft the reply", {
    app: null,
    title: null,
    url: null,
    selection: null,
    image: null,
  });
  peer.sockets.at(-1)?.lose();
  peer.epoch = "after";
  await vi.advanceTimersByTimeAsync(1_000);
}

it("restores a missed question after engine restart instead of waiting forever", async () => {
  const peer = new Peer();
  const events: SessionEvent[] = [];
  await accepted(peer, events);
  expect(events.map((event) => event.type)).toEqual(["questions.asked", "message.complete"]);
  expect(events.at(-1)?.payload).toMatchObject({ status: "complete", text: "Which date?" });
});

it("restores a missed question as the AskUserQuestion step that asked it", async () => {
  const peer = new Peer();
  const events: SessionEvent[] = [];
  const asked = { call_id: "ask-1", name: "AskUserQuestion", doing: "", did: "", summary: "" };
  peer.task = { ...peer.task, steps: [{ ...asked, status: "completed" }] };
  await accepted(peer, events);
  expect(events.at(0)?.payload).toMatchObject({ tool_call_id: "ask-1" });
});

it("restores a missed Check-in as Atlas's answer, not a problem", async () => {
  const peer = new Peer();
  const events: SessionEvent[] = [];
  const words = "I've drafted 12 of 40 replies. Shall I keep going?";
  peer.task = { ...peer.task, wait_reason: "check-in", result: words, checkpoint: words };
  await accepted(peer, events);
  expect(events.map((event) => event.type)).toEqual(["message.complete"]);
  expect(events.at(-1)?.payload).toMatchObject({
    status: "complete",
    text: words,
    error: null,
    checked_in: true,
  });
});

it("retries a failed durable snapshot even when replay now has a valid cursor", async () => {
  const peer = new Peer();
  const events: SessionEvent[] = [];
  peer.task = { ...peer.task, status: "completed", wait_reason: null, result: "Thursday works." };
  peer.refuseListOnce = true;
  await accepted(peer, events);
  expect(events).toEqual([]);
  await vi.advanceTimersByTimeAsync(5_000);
  expect(events).toHaveLength(1);
  expect(events[0]?.payload).toMatchObject({ status: "complete", text: "Thursday works." });
});

it("decides a card as clicked or said: approval.decide with its by, the card as it now stands back", async () => {
  const peer = new Peer();
  vi.stubGlobal(
    "WebSocket",
    class extends FakeSocket {
      constructor(url: string, protocols?: string | string[]) {
        super(url, protocols, peer);
        peer.sockets.push(this);
      }
    },
  );
  client = new EngineClient({ address: async () => ({ url: "ws://atlas/ws", token: "test" }) });
  client.start();
  await settle();

  const engine = composeEngine(client);
  const card = await engine.decide("card-1", "approve", "pressed");
  await engine.decide("card-1", "dismiss", "spoken");

  expect(peer.decided).toMatchObject([
    { approval_id: "card-1", decision: "approve", by: "pressed" },
    { approval_id: "card-1", decision: "dismiss", by: "spoken" },
  ]);
  expect(card.status).toBe("sending");
});

it("a decision with no connection open never left: it rejects as not sent", async () => {
  client = new EngineClient({ address: async () => ({ url: "ws://atlas/ws", token: "test" }) });
  const engine = composeEngine(client);
  await expect(engine.decide("card-1", "approve", "pressed")).rejects.toBeInstanceOf(NotSentError);
});

it("changes a card as said: approval.revise with the words, approval.value with the figure, the card back", async () => {
  const peer = new Peer();
  vi.stubGlobal(
    "WebSocket",
    class extends FakeSocket {
      constructor(url: string, protocols?: string | string[]) {
        super(url, protocols, peer);
        peer.sockets.push(this);
      }
    },
  );
  client = new EngineClient({ address: async () => ({ url: "ws://atlas/ws", token: "test" }) });
  client.start();
  await settle();

  const engine = composeEngine(client);
  const rewritten = await engine.revise("card-1", "make it shorter");
  await engine.value("card-1", { amount_cents: 3_000_000, currency: "USD", book: "grow" });

  expect(peer.changed).toMatchObject([
    { approval_id: "card-1", words: "make it shorter" },
    { approval_id: "card-1", amount_cents: 3_000_000, currency: "USD", book: "grow" },
  ]);
  expect(rewritten.edited).toBe(true);
});

it("hears every approval.update as the card it carries, whichever session's, until unsubscribed", async () => {
  const peer = new Peer();
  vi.stubGlobal(
    "WebSocket",
    class extends FakeSocket {
      constructor(url: string, protocols?: string | string[]) {
        super(url, protocols, peer);
        peer.sockets.push(this);
      }
    },
  );
  client = new EngineClient({ address: async () => ({ url: "ws://atlas/ws", token: "test" }) });
  client.start();
  await settle();
  const engine = composeEngine(client);
  const heard: string[] = [];
  const stop = engine.onCardChange((card) => heard.push(`${card.id} ${card.status}`));
  const update = (seq: number, card: ReturnType<typeof draftedCard>) =>
    peer.sockets.at(-1)?.deliver({
      jsonrpc: "2.0",
      method: "event",
      params: { type: "approval.update", session_id: "chat-9", seq, payload: { card } },
    });

  update(1, draftedCard({ status: "sending" }));
  await settle();
  stop();
  update(2, draftedCard({ status: "sent" }));
  await settle();

  expect(heard).toEqual(["card-1 sending"]);
});
