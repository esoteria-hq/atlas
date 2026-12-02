// An answered JSON-RPC error keeps its `data` on the EngineError (FIX-SPEC-QUEUE batch 3, the
// seventh piece; REVIEW-1-2 section 2): V7's 4015 brings its confirm id, question and expiry
// there. A request that never got an answer has none.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { RpcRequest } from "../../src/contract/generated";
import { EngineClient, EngineError } from "../../src/shared/engine-client";
import { FakeSocket, type SocketPeer } from "./fake-socket";

const DATA = { confirm_id: "c-1", question: "Send it to Sam?", expires_at: 1_800_000_000 };

class Peer implements SocketPeer {
  refusing = false;
  answering = true;
  readonly sockets: FakeSocket[] = [];
  receive(socket: FakeSocket, request: RpcRequest): void {
    if (!this.answering) return;
    if (request.method === "ping")
      return socket.deliver({ jsonrpc: "2.0", id: request.id, result: {} });
    socket.deliver({
      jsonrpc: "2.0",
      id: request.id,
      error: { code: 4015, message: "Ask first.", data: DATA },
    } as never);
  }
  forget(): void {}
}

let peer: Peer;
let client: EngineClient;

beforeEach(() => {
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
});

afterEach(() => {
  client.close();
  vi.unstubAllGlobals();
});

describe("an engine error", () => {
  it("keeps the data the engine answered with", async () => {
    const error = await client.request("session.list", {}).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(EngineError);
    expect(error).toMatchObject({ code: 4015, data: DATA });
  });

  it("has none when the request never got an answer", () => {
    expect(new EngineError(null, "Atlas can't be reached.").data).toBeUndefined();
  });
});
