// Regression tests for main-process Compose controller and reconnect bugs.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type {
  ApprovalCard,
  AskedQuestion,
  MessageCompletePayload,
  RpcMethod,
  RpcMethods,
  RpcRequest,
  SessionEvent,
  TaskView,
} from "../../src/contract/generated";
import { readingMs, RECONNECTING } from "../../src/main/compose/capsule-words";
import { ComposeController, HEARD_MS, STILL_MS } from "../../src/main/compose/controller";
import { composeEngine } from "../../src/main/compose/engine";
import { toTypeOf } from "../../src/main/compose/engine-fields";
import { EngineClient } from "../../src/shared/engine-client";
import { NO_NEEDS } from "../../src/shared/needs-summary";
import { HOLD_MS } from "../../src/shared/status-line";
import { FakeSocket, type SocketPeer } from "../renderer/fake-socket";
import {
  composeHarness,
  draftedCard,
  FakeAtlasWindow,
  FakeComposeEngine,
  FakeComposeHelper,
} from "./compose-harness";
import { FakeClipboard, FakeEscape, FakeVoice } from "./take-harness";

vi.mock("electron", async () => (await import("./fake-capsule-electron")).electron);

const settle = () => vi.advanceTimersByTimeAsync(0);
type Harness = ReturnType<typeof composeHarness>;

async function press(compose: Harness, words: string): Promise<void> {
  compose.voice.final = async () => words;
  compose.controller.handle({ kind: "prepare" });
  await settle();
  compose.controller.handle({ kind: "begin", latched: false });
  compose.controller.handle({ kind: "finish" });
  await settle();
}

function choice(question: string, options: string[]): AskedQuestion {
  return { question, options, answer_kind: "choice", presentation: "question" };
}

describe("Bug 1: stop(working) and cancel() tear down an active session immediately", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("Esc while working and offline interrupts the session, hides the capsule, and ignores late replies", async () => {
    const compose = composeHarness();
    await press(compose, "summarise this thread");
    compose.engine.lose();

    compose.escape.press();

    expect(compose.engine.interrupted).toEqual(["compose-1"]);
    expect(compose.controller.active).toBe(false);
    expect(compose.capsule.view).toEqual({ kind: "hidden" });
    expect(compose.escape.armed).toBe(false);
    expect(compose.engine.listening).toBe(0);

    const shownAfterStop = compose.capsule.views.length;
    compose.engine.answer("Late answer that must not reopen the capsule.");
    await vi.advanceTimersByTimeAsync(HEARD_MS + HOLD_MS + STILL_MS);
    expect(compose.capsule.views.length).toBe(shownAfterStop);
  });

  it("cancel() before Dictate stops Compose timers and prevents late Compose replies from clobbering the capsule", async () => {
    const compose = composeHarness();
    await press(compose, "draft a reply");
    compose.engine.send("status_line.set", { text: "is checking your mail" });
    compose.engine.send("status_line.set", { text: "is writing a draft" });
    compose.controller.handle({ kind: "prepare" });

    compose.controller.cancel();

    expect(compose.engine.interrupted).toEqual(["compose-1"]);
    expect(compose.controller.active).toBe(false);
    expect(compose.capsule.view).toEqual({ kind: "hidden" });
    expect(compose.engine.listening).toBe(0);

    const shownAfterCancel = compose.capsule.views.length;
    await vi.advanceTimersByTimeAsync(HEARD_MS + HOLD_MS + STILL_MS);
    compose.engine.answer("Late Compose draft.");
    expect(compose.capsule.views.length).toBe(shownAfterCancel);
  });

  it("Esc during async modelKey() lookup for your_key closes immediately and suppresses the late notice", async () => {
    const compose = composeHarness();
    let resolveKey!: (view: { use: "needs-key"; plan: "own-key" }) => void;
    compose.engine.modelKey = () =>
      new Promise((resolve) => {
        resolveKey = resolve;
      });
    await press(compose, "reply yes");
    compose.engine.answer("", "error", { reason: "your_key" });

    compose.escape.press();

    expect(compose.controller.active).toBe(false);
    expect(compose.capsule.view).toEqual({ kind: "hidden" });

    const shownAfterEscape = compose.capsule.views.length;
    resolveKey({ use: "needs-key", plan: "own-key" });
    await settle();
    expect(compose.capsule.views.length).toBe(shownAfterEscape);
  });
});

describe("Bug 2: multi-round QuestionsView click keeps the capsule prompted", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("two-round answered() past PRESS_LINGER_MS keeps showing working and the final answer", async () => {
    const { CapsuleWindow, PRESS_LINGER_MS } = await import("../../src/main/capsule");
    const capsule = new CapsuleWindow({ platform: "darwin" });
    capsule.open();
    capsule.rendererReady();
    const helper = new FakeComposeHelper();
    const voice = new FakeVoice();
    const engine = new FakeComposeEngine();
    const clipboard = new FakeClipboard();
    const escape = new FakeEscape();
    const tab = new FakeEscape();
    const door = new FakeEscape();
    const atlasWindow = new FakeAtlasWindow();
    const controller = new ComposeController({
      writing: undefined,
      helper,
      capsule,
      openVoice: voice.open,
      engine,
      clipboard,
      escape,
      tab,
      door,
      openSession: () => undefined,
      ring: { show: () => undefined },
      refusal: () => null,
      resetGesture: () => undefined,
      startLatched: () => undefined,
      newPressId: () => "press-1",
      typingOwner: () => "fixture",
      pasteKey: "⌘V",
      atlasWindow,
      openApprovals: () => undefined,
      beat: () => undefined,
      needsNow: () => NO_NEEDS,
      accessibilityOn: async () => true,
      platform: "darwin",
      openSettings: () => undefined,
      openConnectors: () => undefined,
    });
    capsule.onMic(() => undefined);

    voice.final = async () => "schedule with Priya";
    controller.handle({ kind: "prepare" });
    await settle();
    controller.handle({ kind: "begin", latched: false });
    controller.handle({ kind: "finish" });
    controller.micEvent({ takeId: "press-1", kind: "closed", drained: true });
    await settle();

    engine.send("questions.asked", {
      tool_call_id: "q1",
      questions: [choice("Which day?", ["Monday", "Tuesday"])],
    });
    engine.answer("Pick a day.");
    expect(capsule.inspect().view).toBe("questions");

    controller.answered(["Monday"]);
    await settle();
    expect(capsule.inspect().view).toBe("working");

    await vi.advanceTimersByTimeAsync(PRESS_LINGER_MS + 2_000);
    engine.send("questions.asked", {
      tool_call_id: "q2",
      questions: [choice("Which time?", ["10am", "2pm"])],
    });
    engine.answer("Pick a time.");
    expect(capsule.inspect().view).toBe("questions");

    controller.answered(["2pm"]);
    await settle();
    expect(capsule.inspect().view).toBe("working");

    engine.answer("Monday at 2pm works.");
    expect(capsule.inspect().view).toBe("answer");
  });
});

describe("Bug 3 (main): reading flag resets when a follow-up starts", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("auto-closes a follow-up answer even if the previous answer was hovered before pressing", async () => {
    const compose = composeHarness();
    await press(compose, "draft a reply");
    compose.engine.answer("First draft.");
    compose.controller.readingPressed(true);

    await press(compose, "make it shorter");
    compose.engine.answer("Short.");

    await vi.advanceTimersByTimeAsync(readingMs("Short.") + 100);
    expect(compose.capsule.view).toEqual({ kind: "hidden" });
  });
});

describe("Bug 4: lost() timers, HeldLine heard check, and copyPressed() error fallback", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("lost() while working keeps RECONNECTING without being overwritten by pending heard or HeldLine timers", async () => {
    const compose = composeHarness();
    await press(compose, "check my calendar");
    compose.engine.send("status_line.set", { text: "is checking your calendar" });
    compose.engine.send("status_line.set", { text: "is reading invites" });

    compose.engine.lose();
    expect(compose.capsule.view).toEqual({ kind: "working", going: true, line: RECONNECTING });

    await vi.advanceTimersByTimeAsync(HEARD_MS + HOLD_MS + 100);
    expect(compose.capsule.view).toEqual({ kind: "working", going: true, line: RECONNECTING });

    compose.controller.handle({ kind: "prepare" });
    await vi.advanceTimersByTimeAsync(STILL_MS + 10);
    expect(compose.capsule.view).toEqual({ kind: "working", going: true, line: RECONNECTING });
  });

  it("shows a new Status line immediately when heard text is already gone before HEARD_MS elapses", async () => {
    const compose = composeHarness();
    await press(compose, "check my mail");
    await vi.advanceTimersByTimeAsync(100);
    compose.engine.lose();
    expect(compose.capsule.view).toEqual({ kind: "working", going: true, line: RECONNECTING });

    await vi.advanceTimersByTimeAsync(100);
    compose.engine.send("status_line.set", { text: "is writing your reply" });
    expect(compose.capsule.view).toEqual({
      kind: "working",
      going: true,
      line: "Writing your reply…",
    });
  });

  it("copyPressed() failure preserves app, seen, openable, and settled on the answer view", async () => {
    const compose = composeHarness();
    await press(compose, "summarize this page");
    compose.engine.send("message.complete", {
      status: "complete",
      text: "Summary text.",
      error: null,
      openable: true,
      usage: {
        input_tokens: 0,
        cached_tokens: 0,
        cache_write_tokens: 0,
        output_tokens: 0,
        reasoning_tokens: 0,
        cost_usd: 0,
      },
    } as MessageCompletePayload);
    compose.controller.click(10, 10);
    compose.clipboard.writeText = async () => {
      throw new Error("clipboard busy");
    };

    compose.controller.copyPressed();
    await settle();

    expect(compose.capsule.view).toMatchObject({
      kind: "answer",
      text: "Summary text.",
      app: "Google Chrome",
      seen: { mark: "eye", words: "Google Chrome" },
      openable: true,
      settled: true,
      line: "Couldn't copy. Your words are kept here.",
    });
  });
});

class ReconnectPeer implements SocketPeer {
  readonly refusing = false;
  readonly sockets: FakeSocket[] = [];
  epoch = "before";
  task: TaskView = {
    id: "task",
    session_id: "compose",
    instruction: "Invite Priya",
    compose_message_id: 1,
    pending_approval_ids: ["card-99"],
    parent_id: null,
    superseded: false,
    status: "waiting",
    wait_reason: "approval",
    result: "Waiting for approval.",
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
  cards: ApprovalCard[] = [];
  additional: TaskView[] = [];
  stopped: unknown[] = [];
  interrupted: unknown[] = [];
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
        answer({ tasks: [this.task, ...this.additional] });
        break;
      case "task.stop":
        this.stopped.push(request.params);
        answer({ accepted: true });
        break;
      case "session.interrupt":
        this.interrupted.push(request.params);
        answer({ status: "interrupted" });
        break;
      case "approval.list":
        answer({ cards: this.cards });
        break;
      default:
        answer({});
    }
  }
}

describe("Bug 5: stale reconnect restore() preserves approval waits and safe to_type/acted defaults", () => {
  let client: EngineClient;

  beforeEach(() => vi.useFakeTimers());
  afterEach(() => {
    client.close();
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  async function connect(peer: ReconnectPeer) {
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
    client.start();
    await settle();
    return engine;
  }

  async function restart(peer: ReconnectPeer) {
    peer.sockets.at(-1)?.lose();
    peer.epoch = "after";
    await vi.advanceTimersByTimeAsync(1_000);
  }

  async function reconnect(peer: ReconnectPeer): Promise<SessionEvent[]> {
    const events: SessionEvent[] = [];
    const engine = await connect(peer);
    const accepted = await engine.submit("Invite Priya", {
      app: null,
      title: null,
      url: null,
      selection: null,
      image: null,
    });
    engine.onEvent(
      (event) => events.push(event),
      () => accepted.message_id,
    );
    await restart(peer);
    return events;
  }

  it("restores a waiting approval card instead of turning wait_reason=approval into an error", async () => {
    const peer = new ReconnectPeer();
    const pending = draftedCard({ id: "card-99", session_id: "compose", status: "pending" });
    peer.cards = [pending];

    const events = await reconnect(peer);

    expect(events.map((event) => event.type)).toEqual(["approval.request", "message.complete"]);
    expect(events[0]?.payload).toEqual({ card: pending });
    expect(events[1]?.payload).toMatchObject({ status: "complete", error: null });
  });

  const grant = draftedCard({ session_id: "compose", kind: "mac_app.use", id: "card-99" });
  const old = { ...grant, id: "older-press" };

  it("never repeats the old review prompt for a click without a receipt", async () => {
    const peer = new ReconnectPeer();
    peer.task = {
      ...peer.task,
      wait_reason: "reconciliation",
      pending_approval_ids: [],
      result: "Review the click in Atlas.",
      steps: [
        {
          name: "ClickInComputerApp",
          call_id: "named_control_pair_x",
          status: "uncertain",
          doing: "",
          did: "",
          summary: "",
        },
      ],
    };
    const events = await reconnect(peer);
    expect(events.map((event) => event.type)).toEqual(["message.complete"]);
    expect(events[0]?.payload).toMatchObject({
      status: "error",
      text: "",
      error: "The click may have gone through. Check the app before trying again.",
      to_type: false,
      acted: false,
    });
  });

  async function watch(peer: ReconnectPeer, shown = grant) {
    const engine = await connect(peer);
    await engine.submit("Use Paper", {
      app: null,
      title: null,
      url: null,
      selection: null,
      image: null,
    });
    const changed = vi.fn();
    const missing = vi.fn();
    engine.onCardChange(changed, shown, missing);
    return { changed, missing };
  }

  it("an expired replay replaces a shown click with its uncertain receipt and makes no decision", async () => {
    const peer = new ReconnectPeer();
    const click = draftedCard({
      session_id: "compose",
      id: grant.id,
      kind: "auto_review.action",
      body: {
        kind: "auto_review.action",
        resumes_voice_click: true,
        auto_review: {
          reason: "Confirm",
          app: "Paper",
          rule: null,
          review_failed: false,
          why_failed: null,
          lines: [],
        },
      },
    });
    peer.cards = [click];
    const compose = composeHarness();
    Object.assign(compose.engine, await connect(peer));
    const decide = vi.spyOn(compose.engine, "decide");
    await press(compose, "Check Music");
    await restart(peer);
    expect(compose.capsule.view).toMatchObject({ card: { id: click.id, waiting: true } });
    peer.cards = [old, { ...click, status: "unknown", lifecycle: { status: "unknown" } }];
    await restart(peer);
    expect(compose.capsule.view).toMatchObject({
      kind: "answer",
      insertable: false,
      line: null,
      text: "The click may have gone through. Check the app before trying again.",
    });
    expect(compose.capsule.view).not.toHaveProperty("card");
    expect(decide).not.toHaveBeenCalled();
  });

  it("reloads only the shown grant receipt when replay expires", async () => {
    const peer = new ReconnectPeer();
    const ended: ApprovalCard = {
      ...grant,
      status: "dismissed",
      lifecycle: { status: "dismissed", decided_by: null },
    };
    peer.cards = [old, ended];
    const { changed, missing } = await watch(peer);
    await restart(peer);
    expect(changed).toHaveBeenCalledExactlyOnceWith(ended);
    expect(missing).not.toHaveBeenCalled();
  });

  it.each(["absent", "ambiguous", "another session", "another task"])(
    "closes a shown grant if the receipt is %s",
    async (why) => {
      const peer = new ReconnectPeer();
      if (why === "ambiguous") peer.cards = [grant, grant];
      if (why === "another session") peer.cards = [{ ...grant, session_id: "other" }];
      if (why === "another task") {
        peer.cards = [grant];
        peer.task.pending_approval_ids = [old.id];
      }
      const { changed, missing } = await watch(peer);
      await restart(peer);
      expect(missing).toHaveBeenCalledTimes(1);
      expect(changed).not.toHaveBeenCalled();
    },
  );

  it("a later live update wins over a delayed receipt lookup", async () => {
    const peer = new ReconnectPeer();
    const { changed, missing } = await watch(peer);
    const receive = peer.receive.bind(peer);
    let reply: (() => void) | undefined;
    peer.receive = (socket, request) => {
      if (request.method === "approval.list") reply = () => receive(socket, request);
      else receive(socket, request);
    };
    await restart(peer);
    const done: ApprovalCard = { ...grant, status: "sent" };
    peer.sockets.at(-1)?.deliver({
      jsonrpc: "2.0",
      method: "event",
      params: { type: "approval.update", session_id: "compose", seq: 3, payload: { card: done } },
    });
    await settle();
    if (!reply) throw new Error("Expected a pending lookup");
    reply();
    await settle();
    expect(changed).toHaveBeenCalledExactlyOnceWith(done);
    expect(missing).not.toHaveBeenCalled();
  });

  it("leaves other cards alone on expired replay", async () => {
    const peer = new ReconnectPeer();
    const { changed, missing } = await watch(peer, draftedCard({ session_id: "compose" }));
    await restart(peer);
    expect(changed).not.toHaveBeenCalled();
    expect(missing).not.toHaveBeenCalled();
  });

  it("replaces pre-disconnect cards with only the grant owned by this press", async () => {
    const peer = new ReconnectPeer();
    peer.cards = [old, grant];
    const compose = composeHarness();
    Object.assign(compose.engine, await connect(peer));
    await press(compose, "Open Notes");
    peer.sockets.at(-1)?.deliver({
      jsonrpc: "2.0",
      method: "event",
      params: { type: "approval.request", session_id: "compose", seq: 1, payload: { card: old } },
    });
    await restart(peer);
    expect(compose.capsule.view).toMatchObject({
      kind: "answer",
      line: "App access for this request",
      card: { id: grant.id, waiting: true },
    });
    compose.escape.press();
    await settle();
    expect(peer.stopped).toEqual([expect.objectContaining({ task_id: peer.task.id })]);
    expect(peer.interrupted).toEqual([]);
  });

  it.each([
    { compose_message_id: null },
    { compose_message_id: 2 },
    { session_id: "unrelated" },
    { pending_approval_ids: [] },
    { pending_approval_ids: ["other"] },
    { stop_requested: true },
    { superseded: true },
  ])("never recovers a grant on a mismatched or inactive root %j", async (patch) => {
    const peer = new ReconnectPeer();
    peer.task = { ...peer.task, ...patch };
    peer.cards = [grant];
    const events = await reconnect(peer);
    expect(events.map((event) => event.type)).toEqual(["message.complete"]);
    expect(events[0]?.payload).toMatchObject({ status: "error" });
  });

  it("never chooses between ambiguous roots or borrows a pending card from a sibling", async () => {
    const peer = new ReconnectPeer();
    peer.cards = [old, grant];
    peer.additional = [{ ...peer.task, id: "sibling", pending_approval_ids: [old.id] }];
    const events = await reconnect(peer);
    expect(events.map((event) => event.type)).toEqual(["message.complete"]);
    expect(events[0]?.payload).toMatchObject({ status: "error" });
  });

  it("refuses a settled grant even with another pending grant in the same session", async () => {
    const peer = new ReconnectPeer();
    peer.cards = [old, { ...grant, status: "sent" }];
    const events = await reconnect(peer);
    expect(events.map((event) => event.type)).toEqual(["message.complete"]);
    expect(events[0]?.payload).toMatchObject({ status: "error" });
  });

  it("does not interrupt a newer task in the reused session when Escape comes late", async () => {
    const peer = new ReconnectPeer();
    peer.cards = [grant];
    const compose = composeHarness();
    Object.assign(compose.engine, await connect(peer));
    await press(compose, "Open Notes");
    await restart(peer);
    expect(compose.capsule.view).toMatchObject({ card: { id: grant.id } });
    peer.task = { ...peer.task, id: "later", compose_message_id: 2 };
    compose.escape.press();
    await settle();
    expect(peer.stopped).toEqual([]);
    expect(peer.interrupted).toEqual([]);
  });

  it("defaults recovered completed answers to non-insertable to_type=false and acted=false", async () => {
    const peer = new ReconnectPeer();
    peer.task = {
      ...peer.task,
      status: "completed",
      wait_reason: null,
      result: "The Q4 total is $42,000.",
    };

    const events = await reconnect(peer);

    expect(events).toHaveLength(1);
    const complete = events[0];
    if (!complete || complete.type !== "message.complete") throw new Error("expected complete");
    expect(complete.payload.status).toBe("complete");
    expect(complete.payload.to_type).toBe(false);
    expect(complete.payload.acted).toBe(false);
    expect(toTypeOf(complete.payload)).toBe(false);
  });
});
