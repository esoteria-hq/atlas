// The chat socket's lifecycle as its users see it: the state it says it is in, a silent socket
// dropped and dialled again, the waits between dials (Grok Bot's: 1 s rising to 60 s, a few
// seconds at random after the engine closed it, at once when the network returns), close() saying
// so, and a followed chat carried on after a drop with every event once.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { RpcRequest, RpcSuccess, SessionEvent } from "../../src/contract/generated";
import { type ConnectionState, EngineClient, NotSentError } from "../../src/shared/engine-client";
import { FakeSocket, type SocketPeer } from "./fake-socket";

const SESSION = "acme";

/** An engine with one chat: it numbers the chat's events, keeps those after `keptAfter` for
 * replay, and answers pings while `answering`. */
class Peer implements SocketPeer {
  refusing = false;
  answering = true;
  readonly sockets: FakeSocket[] = [];
  readonly requests: RpcRequest[] = [];
  readonly events: SessionEvent[] = [];
  /** Events numbered up to here are no longer kept for replay. */
  keptAfter = 0;
  /** Catch-ups read but not yet answered, while `slowCatchUp`. */
  slowCatchUp = false;
  readonly catchUps: (() => void)[] = [];

  receive(socket: FakeSocket, request: RpcRequest): void {
    this.requests.push(request);
    if (!this.answering) return;
    const answer = (result: RpcSuccess["result"]) =>
      socket.deliver({ jsonrpc: "2.0", id: request.id, result });
    switch (request.method) {
      case "ping":
        return answer({});
      case "session.resume":
        return answer({ running: true, inflight: null, epoch: "e1", latest_seq: this.latest });
      case "session.events.since": {
        const { params } = request;
        const last_seen = "last_seen" in params ? params.last_seen : 0;
        const truncated = last_seen < this.keptAfter;
        const caughtUp = () =>
          answer({
            events: truncated ? [] : this.events.filter(({ seq }) => seq > last_seen),
            latest_seq: this.latest,
            truncated,
            epoch: "e1",
          });
        if (this.slowCatchUp) this.catchUps.push(caughtUp);
        else caughtUp();
        return;
      }
    }
  }

  forget(): void {}

  get latest(): number {
    return this.events.at(-1)?.seq ?? 0;
  }

  get socket(): FakeSocket | undefined {
    return this.sockets.at(-1);
  }

  /** The chat's reply goes on by `delta`, sent to the socket open now, if any. */
  says(delta: string): void {
    this.publish({
      type: "message.delta",
      session_id: SESSION,
      seq: this.latest + 1,
      payload: { text: delta },
    });
  }

  /** The chat is titled: like a card's events, sent to every socket of the profile, whether it
   * has caught up on the chat or not. */
  titles(title: string): void {
    this.publish({
      type: "session.title",
      session_id: SESSION,
      seq: this.latest + 1,
      payload: { title },
    });
  }

  private publish(event: SessionEvent): void {
    this.events.push(event);
    const socket = this.socket;
    if (socket?.readyState === FakeSocket.OPEN)
      socket.deliver({ jsonrpc: "2.0", method: "event", params: event });
  }

  calls(method: string): number {
    return this.requests.filter((request) => request.method === method).length;
  }
}

let peer: Peer;
let client: EngineClient;
let states: ConnectionState[];

const wait = (ms: number) => vi.advanceTimersByTimeAsync(ms);

function connect(options: { random?: () => number } = {}) {
  client = new EngineClient({
    address: async () => ({ url: "ws://engine.test/ws", token: "test" }),
    ...options,
  });
  client.onState((state) => states.push(state));
  client.start();
}

beforeEach(() => {
  vi.useFakeTimers();
  peer = new Peer();
  states = [];
  const engine = peer;
  vi.stubGlobal(
    "WebSocket",
    class extends FakeSocket {
      constructor(url: string, protocols?: string | string[]) {
        super(url, protocols, engine);
        engine.sockets.push(this);
      }
    },
  );
});

afterEach(() => {
  client.close();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("the chat socket's lifecycle", () => {
  it("a socket that says nothing for 60 s, pings unanswered, is dropped and dialled again", async () => {
    connect();
    await wait(0);
    expect(client.state).toBe("open");

    peer.answering = false;
    await wait(59_999);
    expect(peer.sockets).toHaveLength(1);
    expect(client.state).toBe("open");

    await wait(1);
    expect(client.state).toBe("reconnecting");
    expect(peer.socket?.readyState).toBe(FakeSocket.CLOSED);

    peer.answering = true;
    await wait(1_000);
    expect(peer.sockets).toHaveLength(2);
    expect(client.state).toBe("open");
  });

  it("a socket that keeps answering its pings stays open however long nothing else is said", async () => {
    connect();
    await wait(10 * 60_000);

    expect(peer.sockets).toHaveLength(1);
    expect(client.state).toBe("open");
    expect(peer.calls("ping")).toBe(40);
  });

  // Grok Bot's failure backoff has no jitter (main.cjs @792103): whatever the random, the waits
  // are exact.
  it("dials again 1 s after a failed dial, then twice as long each time, up to 60 s", async () => {
    peer.refusing = true;
    connect({ random: () => 0.9 });
    await wait(0);
    expect(peer.sockets).toHaveLength(1);

    const dials: number[] = [];
    for (let second = 1; second <= 250; second += 1) {
      const before = peer.sockets.length;
      await wait(1_000);
      if (peer.sockets.length > before) dials.push(second);
    }

    expect(dials).toEqual([1, 3, 7, 15, 31, 63, 123, 183, 243]);
    expect(client.state).toBe("connecting");
  });

  it("an open socket the engine closed dials again after a wait at random of 0.5 to 3 s", async () => {
    for (const [random, after] of [
      [0, 500],
      [0.5, 1_750],
      [0.9, 2_750],
    ] as const) {
      peer = new Peer();
      states = [];
      const engine = peer;
      vi.stubGlobal(
        "WebSocket",
        class extends FakeSocket {
          constructor(url: string, protocols?: string | string[]) {
            super(url, protocols, engine);
            engine.sockets.push(this);
          }
        },
      );
      connect({ random: () => random });
      await wait(0);
      peer.socket?.lose(1012);

      await wait(after - 1);
      expect(peer.sockets).toHaveLength(1);
      await wait(1);
      expect(peer.sockets).toHaveLength(2);
      client.close();
    }
  });

  it("when the network returns, a dial waiting its turn goes within 250 ms", async () => {
    peer.refusing = true;
    connect({ random: () => 0.9999 });
    await wait(31_000);
    const before = peer.sockets.length;

    peer.refusing = false;
    client.reachable();
    await wait(250);

    expect(peer.sockets).toHaveLength(before + 1);
    expect(client.state).toBe("open");
  });

  it("says each state it moves to once, and closed once close() is called, dialling no more", async () => {
    connect();
    await wait(0);
    peer.socket?.lose();
    await wait(1_000);

    client.close();
    client.close();
    await wait(120_000);

    expect(states).toEqual(["open", "reconnecting", "open", "closed"]);
    expect(client.state).toBe("closed");
    expect(peer.sockets).toHaveLength(2);
  });

  it("made but not started yet, it says it is connecting, and refuses a read made first at once", async () => {
    client = new EngineClient({ address: async () => null });

    expect(client.state).toBe("connecting");
    await expect(client.request("session.list", {})).rejects.toBeInstanceOf(NotSentError);
  });

  it("started again after close(), it connects", async () => {
    connect();
    await wait(0);
    client.close();

    client.start();
    await wait(0);

    expect(states).toEqual(["open", "closed", "connecting", "open"]);
    expect(peer.sockets).toHaveLength(2);
  });

  // ESO-484: a window's first reads often go before its socket opens: each failed at once, and Home
  // said "Atlas couldn't read today's work" until the socket opened and it read again (run
  // 2026-11-25-14-22-47-35).
  it("a request made before its first socket opens is sent once it opens", async () => {
    connect();
    const early = client.request("ping", {});
    await wait(0);

    await expect(early).resolves.toEqual({});
    expect(peer.calls("ping")).toBe(1);
  });

  // ESO-548: the website's first sockets are often turned away (the server sets the user's Atlas
  // up, or its engine restarts) and it dials again a second later; a press meanwhile said
  // "Couldn't send your note" (run 2026-11-26-09-09-15-408127).
  it("a request made while its first sockets are turned away is sent once one opens", async () => {
    peer.refusing = true;
    connect();
    let answered = false;
    const early = client.request("ping", {}).then((result) => {
      answered = true;
      return result;
    });
    await wait(3_100);
    expect(peer.sockets).toHaveLength(3);
    expect(answered).toBe(false);

    peer.refusing = false;
    await wait(4_000);

    await expect(early).resolves.toEqual({});
    expect(peer.calls("ping")).toBe(1);
  });

  it("a request made while it starts is refused once it hasn't opened in 10 s", async () => {
    peer.refusing = true;
    connect();
    let refusedAt: number | null = null;
    const refused = client.request("session.list", {}).catch((error: unknown) => {
      refusedAt = Date.now();
      return error;
    });
    const startedAt = Date.now();
    await wait(9_999);
    expect(refusedAt).toBeNull();
    await wait(1);

    expect(await refused).toMatchObject({ code: null, message: "Atlas can't be reached." });
    expect(refusedAt).toBe(startedAt + 10_000);
    expect(peer.calls("session.list")).toBe(0);
  });

  it("a press made while it starts is refused once it hasn't opened in 10 s, and never goes after", async () => {
    peer.refusing = true;
    connect();
    const refused = expect(
      client.once("feedback.send", { words: "Love the briefs" }),
    ).rejects.toBeInstanceOf(NotSentError);
    await wait(10_000);
    await refused;

    peer.refusing = false;
    await wait(60_000);
    expect(client.state).toBe("open");
    expect(peer.calls("feedback.send")).toBe(0);
    expect(peer.calls("request.status")).toBe(0);
  });

  it("a request held while it starts is refused when it closes", async () => {
    peer.refusing = true;
    connect();
    const refused = expect(client.request("session.list", {})).rejects.toMatchObject({
      code: null,
    });
    await wait(0);
    client.close();

    await refused;
  });

  it("a press held while it starts is refused when the user signs out, and never goes once it opens", async () => {
    peer.refusing = true;
    connect();
    const refused = expect(
      client.once("feedback.send", { words: "Love the briefs" }),
    ).rejects.toBeInstanceOf(NotSentError);
    await wait(1_500);
    client.endHold();
    await refused;
    await expect(client.request("session.list", {})).rejects.toBeInstanceOf(NotSentError);

    peer.refusing = false;
    await wait(60_000);
    expect(client.state).toBe("open");
    expect(peer.calls("feedback.send")).toBe(0);
    expect(peer.calls("session.list")).toBe(0);
  });

  it("says a press waits from the moment it is held until its first socket opens; reads alone don't", async () => {
    peer.refusing = true;
    connect();
    const told: boolean[] = [];
    client.onPressHeld((held) => told.push(held));
    void client.request("session.list", {}).catch(() => undefined);
    expect(client.pressHeld).toBe(false);

    const note = client.once("feedback.send", { words: "Love the briefs" });
    await wait(0);
    expect(client.pressHeld).toBe(true);

    peer.refusing = false;
    await wait(2_000);
    expect(client.state).toBe("open");
    expect(client.pressHeld).toBe(false);
    expect(told).toEqual([true, false]);
    void note.catch(() => undefined);
  });

  it("a press cancelled while it waits for its first socket is refused, never goes, and takes no key", async () => {
    peer.refusing = true;
    connect();
    const cancel = new AbortController();
    const note = client.once("feedback.send", { words: "Never mind" }, { cancel: cancel.signal });
    await wait(0);
    expect(client.pressHeld).toBe(true);

    cancel.abort();
    await expect(note).rejects.toBeInstanceOf(NotSentError);
    expect(client.pressHeld).toBe(false);

    peer.refusing = false;
    await wait(2_000);
    expect(client.state).toBe("open");
    expect(peer.calls("feedback.send")).toBe(0);
    expect(peer.calls("request.status")).toBe(0);
  });

  it("a request made while dialling again after a drop fails at once", async () => {
    connect();
    await wait(0);
    peer.socket?.lose();
    await wait(0);
    expect(client.state).toBe("reconnecting");

    await expect(client.request("session.list", {})).rejects.toMatchObject({ code: null });
  });

  it("a request made once it hasn't opened in 10 s fails at once, saying Atlas isn't connected", async () => {
    peer.refusing = true;
    connect();
    await wait(10_000);

    await expect(client.request("session.list", {})).rejects.toMatchObject({
      code: null,
      // R191: the window's one phrase for Atlas out of reach.
      message: "Atlas can't be reached.",
    });
  });
});

describe("a followed chat after a drop", () => {
  const heard = () => {
    const said: string[] = [];
    client.onSession(SESSION, (event) => {
      if (event.type === "message.delta") said.push(event.payload.text);
      if (event.type === "session.title") said.push(`[${event.payload.title}]`);
    });
    return said;
  };

  it("a drop mid-reply carries on from the last event seen, losing none and repeating none", async () => {
    connect();
    await wait(0);
    const said = heard();
    await client.request("session.resume", { session_id: SESSION });
    peer.says("One, ");
    peer.says("two, ");
    await wait(0);

    peer.socket?.lose();
    peer.says("three, ");
    await wait(1_000);
    peer.says("four.");
    await wait(0);

    expect(said).toEqual(["One, ", "two, ", "three, ", "four."]);
    expect(peer.calls("session.events.since")).toBe(1);
  });

  it("a title that comes before the catch-up's answer loses none of what the drop missed", async () => {
    connect();
    await wait(0);
    const said = heard();
    await client.request("session.resume", { session_id: SESSION });
    peer.says("One, ");
    await wait(0);

    peer.socket?.lose();
    peer.says("two, ");
    peer.slowCatchUp = true;
    await wait(1_000);
    peer.titles("Acme pilot");
    peer.says("three.");
    for (const caughtUp of peer.catchUps.splice(0)) caughtUp();
    await wait(0);

    expect(said).toEqual(["One, ", "two, ", "[Acme pilot]", "three."]);
  });

  it("a silent socket dropped by the watchdog carries the chat on too", async () => {
    connect();
    await wait(0);
    const said = heard();
    await client.request("session.resume", { session_id: SESSION });
    peer.says("One, ");
    await wait(0);

    peer.answering = false;
    await wait(60_000);
    peer.answering = true;
    peer.says("two.");
    await wait(1_000);

    expect(said).toEqual(["One, ", "two."]);
  });

  it("a drop too long for the engine to replay tells whoever shows the chat to reload it", async () => {
    connect();
    await wait(0);
    const said = heard();
    const reload: string[] = [];
    client.onStale((sessionId) => reload.push(sessionId));
    await client.request("session.resume", { session_id: SESSION });
    peer.says("One, ");
    await wait(0);

    peer.socket?.lose();
    for (const word of ["two, ", "three, ", "four, "]) peer.says(word);
    peer.keptAfter = 3;
    await wait(1_000);
    peer.says("five.");
    await wait(0);

    expect(reload).toEqual([SESSION]);
    expect(said).toEqual(["One, ", "five."]);
  });
});
