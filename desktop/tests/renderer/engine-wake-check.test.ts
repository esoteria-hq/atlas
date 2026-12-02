// After the computer sleeps, the OS may kill the engine's socket without a close, and the window
// would wait for the heartbeat's 60 s with nothing arriving. Waking, the network coming back or
// the window coming to the front checks the socket at once: a hung one is replaced within the
// check's few seconds, an answering one is kept, and a redial waiting through its backoff goes now.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { RpcRequest } from "../../src/contract/generated";
import { EngineClient } from "../../src/shared/engine-client";
import { checkOnWake } from "../../src/renderer/api/wake-checks";
import { FakeSocket, type SocketPeer } from "./fake-socket";

/** An engine that answers pings, unless it hangs (`answering` false), as a socket the OS killed
 * while the computer slept would: no answer and no close. */
class Peer implements SocketPeer {
  refusing = false;
  answering = true;
  readonly sockets: FakeSocket[] = [];
  readonly pings: FakeSocket[] = [];

  receive(socket: FakeSocket, request: RpcRequest): void {
    if (request.method !== "ping") return;
    this.pings.push(socket);
    if (this.answering) socket.deliver({ jsonrpc: "2.0", id: request.id, result: {} });
  }

  forget(): void {}

  get newest(): FakeSocket | undefined {
    return this.sockets.at(-1);
  }
}

let peer: Peer;
let client: EngineClient;

beforeEach(async () => {
  vi.useFakeTimers();
  peer = new Peer();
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
  client = new EngineClient({
    address: async () => ({ url: "ws://engine.test/ws", token: "test" }),
  });
  client.start();
  await vi.advanceTimersByTimeAsync(0);
});

afterEach(() => {
  client.close();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("a check of the socket", () => {
  it("keeps a busy socket that sends anything before the deadline, as the heartbeat does", async () => {
    const busy = peer.newest;
    peer.answering = false;

    client.checkNow();
    await vi.advanceTimersByTimeAsync(1_000);
    busy?.deliver({
      jsonrpc: "2.0",
      method: "event",
      params: { type: "pages.changed", payload: { pages: ["cards"] } },
    });
    await vi.advanceTimersByTimeAsync(3_000);

    expect(peer.sockets).toHaveLength(1);
    expect(busy?.readyState).toBe(FakeSocket.OPEN);
  });

  it("doesn't start the backoff over each time an unreachable engine is checked", async () => {
    peer.refusing = true;
    peer.newest?.lose();
    for (let wake = 0; wake < 6; wake++) {
      client.checkNow();
      await vi.advanceTimersByTimeAsync(0);
    }
    const dialled = peer.sockets.length;

    // The waits went on growing, so the next dial is a minute away (redial.ts), not the first
    // wait's second.
    await vi.advanceTimersByTimeAsync(1_000);
    expect(peer.sockets.length).toBe(dialled);
  });

  it("replaces a hung socket within its few seconds, not the heartbeat's 60", async () => {
    expect(client.state).toBe("open");
    const slept = peer.newest;
    peer.answering = false;

    client.checkNow();
    await vi.advanceTimersByTimeAsync(2_900);
    expect(peer.sockets).toHaveLength(1);
    expect(client.state).toBe("open");

    peer.answering = true;
    await vi.advanceTimersByTimeAsync(100);
    expect(slept?.readyState).toBe(FakeSocket.CLOSED);
    expect(peer.sockets).toHaveLength(2);
    expect(client.state).toBe("open");
  });

  it("keeps a socket that answers", async () => {
    const socket = peer.newest;
    client.checkNow();
    await vi.advanceTimersByTimeAsync(10_000);
    expect(peer.sockets).toEqual([socket]);
    expect(client.state).toBe("open");
  });

  it("is one check at a time: a second trigger joins the one going", async () => {
    peer.answering = false;
    client.checkNow();
    client.checkNow();
    await vi.advanceTimersByTimeAsync(1_000);
    client.checkNow();
    expect(peer.pings).toHaveLength(1);
    await vi.advanceTimersByTimeAsync(2_000);
    expect(peer.sockets).toHaveLength(2);
  });

  it("wakes a redial waiting through its backoff", async () => {
    peer.refusing = true;
    peer.newest?.lose();
    // Refused again and again, the redial now waits seconds between tries.
    await vi.advanceTimersByTimeAsync(5_000);
    const tried = peer.sockets.length;
    peer.refusing = false;

    client.checkNow();
    await vi.advanceTimersByTimeAsync(0);
    expect(peer.sockets).toHaveLength(tried + 1);
    expect(client.state).toBe("open");
  });

  it("does nothing once the client is closed", async () => {
    client.close();
    client.checkNow();
    await vi.advanceTimersByTimeAsync(5_000);
    expect(peer.sockets).toHaveLength(1);
  });
});

describe("what starts a check in the window", () => {
  /** The window and its page as the browser has them, standing in for jsdom's. */
  function page(): { window: EventTarget; document: EventTarget & { visibilityState: string } } {
    const document = Object.assign(new EventTarget(), { visibilityState: "visible" });
    return { window: new EventTarget(), document };
  }

  it("the computer waking, the network back, the page shown or focused", () => {
    const { window, document } = page();
    let wake = (): void => undefined;
    vi.stubGlobal(
      "window",
      Object.assign(window, {
        atlas: {
          power: {
            onWake: (heard: () => void) => {
              wake = heard;
              return () => undefined;
            },
          },
        },
      }),
    );
    vi.stubGlobal("document", document);
    const checks = vi.spyOn(client, "checkNow");

    const stop = checkOnWake(client);
    wake();
    window.dispatchEvent(new Event("online"));
    window.dispatchEvent(new Event("focus"));
    document.dispatchEvent(new Event("visibilitychange"));
    expect(checks).toHaveBeenCalledTimes(4);

    document.visibilityState = "hidden";
    document.dispatchEvent(new Event("visibilitychange"));
    expect(checks).toHaveBeenCalledTimes(4);

    stop();
    window.dispatchEvent(new Event("online"));
    expect(checks).toHaveBeenCalledTimes(4);
  });

  it("at the website, with no wake from main, the network and the page still start one", () => {
    const { window, document } = page();
    vi.stubGlobal("window", Object.assign(window, { atlas: {} }));
    vi.stubGlobal("document", document);
    const checks = vi.spyOn(client, "checkNow");

    const stop = checkOnWake(client);
    window.dispatchEvent(new Event("online"));
    expect(checks).toHaveBeenCalledTimes(1);
    stop();
  });
});
