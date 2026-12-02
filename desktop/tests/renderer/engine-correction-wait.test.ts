// A correction may wait behind a slow cloud action; only the engine can accept or refuse it.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { RpcRequest } from "../../src/contract/generated";
import { EngineClient } from "../../src/shared/engine-client";
import { FakeSocket, type SocketPeer } from "./fake-socket";

let client: EngineClient;
let socket: FakeSocket;
let submission: RpcRequest | undefined;
let submitted = 0;

beforeEach(async () => {
  vi.useFakeTimers();
  submission = undefined;
  submitted = 0;
  const peer: SocketPeer = {
    refusing: false,
    receive(connection, request) {
      socket = connection;
      if (request.method === "ping")
        connection.deliver({ jsonrpc: "2.0", id: request.id, result: {} });
      if (request.method === "prompt.submit") {
        submitted += 1;
        submission = request;
      }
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

it("keeps a correction pending past 30 seconds and accepts its single late acknowledgement", async () => {
  const outcome = client
    .request("prompt.submit", { session_id: "research", text: "Omit Globex" }, { waitForRun: true })
    .catch((error: unknown) => error);
  await vi.advanceTimersByTimeAsync(90_000);
  expect(client.state).toBe("open");
  expect(submission).toBeDefined();
  if (!submission) throw new Error("The correction was not submitted");
  socket.deliver({
    jsonrpc: "2.0",
    id: submission.id,
    result: { status: "steered", message_id: 42 },
  });
  await vi.advanceTimersByTimeAsync(0);
  expect(await outcome).toEqual({ status: "steered", message_id: 42 });
  expect(submitted).toBe(1);
});

it("reports a lost connection without automatically submitting the correction again", async () => {
  const outcome = client
    .request("prompt.submit", { session_id: "research", text: "Omit Globex" }, { waitForRun: true })
    .catch((error: unknown) => error);
  socket.lose();
  await vi.advanceTimersByTimeAsync(500);
  expect(await outcome).toMatchObject({ message: "Lost the connection to Atlas." });
  expect(submitted).toBe(1);
});

it("gives up on a new message the engine never answers", async () => {
  // Review of PR 109: every send had lost its time limit, so a stalled engine left a new
  // message sending for ever.
  const outcome = client
    .request("prompt.submit", { session_id: "research", text: "Hello" })
    .catch((error: unknown) => error);
  await vi.advanceTimersByTimeAsync(31_000);
  expect(await outcome).toMatchObject({ message: "Atlas didn't answer in time." });
});
