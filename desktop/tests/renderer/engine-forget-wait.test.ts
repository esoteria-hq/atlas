// Forget everything takes as long as the user's history does (thousands of chats pass 30 s), and the
// engine carries it to its end whether or not the window waits, so the window waits for its answer
// instead of telling the user it failed (ESO-213).
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { RpcRequest } from "../../src/contract/generated";
import { EngineClient } from "../../src/shared/engine-client";
import { FakeSocket, type SocketPeer } from "./fake-socket";

let client: EngineClient;
let socket: FakeSocket;
let forgetting: RpcRequest | undefined;
let silent = false;

beforeEach(async () => {
  vi.useFakeTimers();
  forgetting = undefined;
  silent = false;
  const peer: SocketPeer = {
    refusing: false,
    receive(connection, request) {
      socket = connection;
      if (silent) return;
      if (request.method === "ping")
        connection.deliver({ jsonrpc: "2.0", id: request.id, result: {} });
      if (request.method === "request.status")
        connection.deliver({ jsonrpc: "2.0", id: request.id, result: { outcome: "not_received" } });
      if (request.method === "rep.forget") forgetting = request;
    },
    forget() {},
  };
  vi.stubGlobal(
    "WebSocket",
    class extends FakeSocket {
      constructor(url: string, protocols?: string | string[]) {
        super(url, protocols, peer);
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

it("waits past 30 seconds for Forget everything and takes its answer when it comes", async () => {
  const outcome = client.once("rep.forget", {}).catch((error: unknown) => error);
  await vi.advanceTimersByTimeAsync(200_000);
  expect(client.state).toBe("open");
  if (!forgetting) throw new Error("Forget everything was not sent");
  const answer = { sessions: 3000, memory: true, kept_left_out: 0 };
  socket.deliver({ jsonrpc: "2.0", id: forgetting.id, result: answer });
  await vi.advanceTimersByTimeAsync(0);
  expect(await outcome).toEqual(answer);
});

it("stops waiting for Forget everything once the engine falls silent", async () => {
  const outcome = client.once("rep.forget", {}).catch((error: unknown) => error);
  await vi.advanceTimersByTimeAsync(0);
  silent = true;
  await vi.advanceTimersByTimeAsync(120_000);
  expect(await outcome).toMatchObject({ code: null, message: "Lost the connection to Atlas." });
});
