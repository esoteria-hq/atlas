// Compose's engine through the public WebSocket client.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type {
  RpcRequest,
  RpcMethod,
  RpcMethods,
  SessionEvent,
  TaskView,
} from "../../src/contract/generated";
import { composeEngine, letGo } from "../../src/main/compose/engine";
import { EngineClient, NotSentError } from "../../src/shared/engine-client";
import { FakeSocket, type SocketPeer } from "../renderer/fake-socket";
import { composeHarness, draftedCard } from "./compose-harness";
import { Helper } from "../../src/main/helper/commands";
import { HelperClient } from "../../src/main/helper/client";
import { FakeHelperChild } from "./fake-helper";
import { say } from "./compose-card-press";

class Peer implements SocketPeer {
  readonly refusing = false;
  readonly sockets: FakeSocket[] = [];
  epoch = "before";
  refuseListOnce = false;
  readonly decided: unknown[] = [];
  readonly changed: unknown[] = [];
  readonly presses: unknown[] = [];
  readonly released: unknown[] = [];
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
        this.presses.push(request.params);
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
      case "compose.release":
        // Never answered, as when the Mac sleeps first.
        this.released.push(request.params);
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

it("binds the fresh Mac photograph to the native window outside the prompt, never the local targets", async () => {
  const peer = new Peer();
  await accepted(peer, []);
  const child = new FakeHelperChild();
  const native = new HelperClient({ spawn: () => child, onKeyEvent: () => undefined });
  native.start();
  const helper = new Helper(native);
  const identity = { pid: 7, window_id: 43, bundle_id: "com.google.Chrome" };
  const image = { media_type: "image/jpeg", data: "/9j/picture" };
  const instruction = "scroll down";
  async function press(fields: Record<string, unknown>, platform: NodeJS.Platform = "darwin") {
    const compose = composeHarness({ platform });
    const captured = helper.captureScreen();
    child.reply({
      ok: true,
      app: "Google Chrome",
      target: "local-insert",
      selection_target: "local-selection",
      ...identity,
      image,
      ...fields,
    });
    compose.helper.capture = await captured;
    compose.engine.submit = composeEngine(client, () => "home-mac").submit;
    const before = peer.presses.length;
    await say(compose, instruction);
    expect(peer.presses.length).toBe(before + 1);
    return peer.presses.at(-1);
  }
  expect(await press({})).toEqual({
    instruction,
    device_id: "home-mac",
    front_window: identity,
    request_key: expect.any(String),
    screen: { app: "Google Chrome", image, title: null, url: null, selection: null, unseen: null },
  });
  expect(await press({}, "win32")).not.toHaveProperty("front_window");
  for (const fields of [
    { window_id: undefined },
    { pid: 0 },
    { pid: "7" },
    { pid: 2 ** 31 },
    { window_id: -1 },
    { window_id: 1.5 },
    { window_id: 2 ** 32 },
    { bundle_id: "" },
    { bundle_id: "org.invalid id" },
    { bundle_id: "x".repeat(257) },
    { bundle_id: "com.kagi.kagimacOS" },
    { url: "https://accounts.google.com/" },
    { app: "1Password" },
    { no_image: "private_window" },
    { no_image: "secure_input" },
    { no_image: "blocked_app" },
    { image: null },
    { image: { ...image, data: "" } },
    { image: { ...image, media_type: "text/plain" } },
  ]) {
    expect(await press(fields)).not.toHaveProperty("front_window");
  }
});

it("only routes a newly seen, permitted app to the computer where the user spoke", async () => {
  const peer = new Peer();
  await accepted(peer, []);
  const engine = composeEngine(client, () => "home-mac");
  const screen = {
    app: "Notes",
    title: null,
    url: null,
    selection: null,
    image: { media_type: "image/jpeg" as const, data: "/9j/picture" },
  };
  const identity = { pid: 42, window_id: 8, bundle_id: "com.apple.Notes" };
  await composeEngine(client, () => null).submit("Unregistered", screen, true, identity);
  expect(peer.presses.at(-1)).not.toHaveProperty("front_window");
  await engine.submit("Open a new note", screen, true);
  expect(peer.presses.at(-1)).not.toHaveProperty("front_window");
  expect(peer.presses.at(-1)).toMatchObject({ device_id: "home-mac" });
  await engine.submit("An earlier view", screen, false, identity);
  expect(peer.presses.at(-1)).not.toHaveProperty("front_window");
  expect(peer.presses.at(-1)).not.toHaveProperty("device_id");
  await engine.submit("No photo", { ...screen, image: null }, true);
  expect(peer.presses.at(-1)).not.toHaveProperty("device_id");
  await engine.submit("No app", { ...screen, app: null }, true);
  expect(peer.presses.at(-1)).not.toHaveProperty("device_id");
  for (const unseen of ["private", "never_look"] as const) {
    await engine.submit("Private", { ...screen, unseen }, true);
    expect(peer.presses.at(-1)).not.toHaveProperty("device_id");
  }
});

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

it.each([true, false])(
  "delivers the card after an early status event, with a replay of that event %s",
  async (replay) => {
    const peer = new Peer();
    const send = (socket: FakeSocket, session: string, seq: number) =>
      socket.deliver({
        jsonrpc: "2.0",
        method: "event",
        params: { type: "session.title", session_id: session, seq, payload: { title: "Early" } },
      });
    const receive = peer.receive.bind(peer);
    peer.receive = (socket, request) => {
      if (request.method === "compose.submit") {
        send(socket, "compose", 1);
        send(socket, "other", 2);
      }
      receive(socket, request);
      if (request.method === "compose.submit") {
        if (replay) send(socket, "compose", 1);
        send(socket, "compose", 3);
        socket.deliver({
          jsonrpc: "2.0",
          method: "event",
          params: {
            type: "approval.request",
            session_id: "compose",
            seq: 2,
            payload: { card: draftedCard({ session_id: "compose", kind: "mac_app.use" }) },
          },
        });
      }
    };
    client = new EngineClient({
      address: async () => ({ url: "ws://atlas/ws", token: "test" }),
      openSocket: (url, protocols) => new FakeSocket(url, protocols, peer),
    });
    const engine = composeEngine(client);
    const heard: SessionEvent[] = [];
    engine.onEvent((event) => heard.push(event));
    client.start();
    await settle();
    await engine.submit("Check the Test target checkbox.", {
      app: "Practice",
      title: "Practice",
      url: null,
      selection: null,
      image: null,
    });
    await settle();
    expect(heard.filter((e) => e.session_id === "compose").map((e) => [e.seq, e.type])).toEqual([
      [1, "session.title"],
      [2, "approval.request"],
      [3, "session.title"],
    ]);
    expect(heard.filter((e) => e.session_id === "other")).toHaveLength(1);
  },
);

it("lets go under a new key each time, so a lost answer never stands in for a later lock", async () => {
  const peer = new Peer();
  await accepted(peer, []);
  await vi.advanceTimersByTimeAsync(2_000);
  letGo(client);
  letGo(client);
  await settle();
  const keyed = { request_key: expect.any(String) };
  expect(peer.released).toEqual([keyed, keyed]);
  expect(peer.released[0]).not.toEqual(peer.released[1]);
});
