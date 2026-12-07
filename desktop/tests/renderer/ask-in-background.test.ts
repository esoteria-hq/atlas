// A background ask (Find a time, Send the link, a check-in) starts a chat of its own; the same ask
// pressed again within a few seconds is the same press.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { PromptSubmitParams } from "../../src/contract/generated";
import { ASKED_AGAIN_MS, askInBackground } from "../../src/renderer/app/session/start-session";
import type { SessionList } from "../../src/renderer/store/sessions";
import { EngineClient } from "../../src/shared/engine-client";
import { FakeEngine } from "./fake-engine";

let engine: FakeEngine;
let client: EngineClient;
const refresh = vi.fn();
const sessions = { refresh } as unknown as SessionList;

beforeEach(async () => {
  refresh.mockClear();
  engine = new FakeEngine();
  vi.stubGlobal("WebSocket", engine.WebSocket);
  client = new EngineClient({
    address: async () => ({ url: "ws://engine.test/ws", token: "test" }),
  });
  client.start();
  await vi.waitFor(() => expect(client.state).toBe("open"), { timeout: 3_000 });
});

afterEach(() => {
  client.close();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const ASK = "Find a time with Dana next week";
const submits = () => engine.requests.filter(({ method }) => method === "prompt.submit");
const chatsStarted = () =>
  new Set(submits().map(({ params }) => (params as PromptSubmitParams).session_id)).size;

it("makes one chat when the same ask is pressed twice within a few seconds, and a new one after", async () => {
  const ask = () => askInBackground({ engine: client, sessions }, ASK, "Atlas is on it.");

  expect(ask()).toBe(true);
  await vi.waitFor(() => expect(refresh).toHaveBeenCalledTimes(1));
  expect(ask()).toBe(true);
  await vi.waitFor(() => expect(refresh).toHaveBeenCalledTimes(2));

  expect(chatsStarted()).toBe(1);

  vi.useFakeTimers({ now: Date.now() + ASKED_AGAIN_MS + 1, toFake: ["Date"] });
  expect(ask()).toBe(true);
  await vi.waitFor(() => expect(refresh).toHaveBeenCalledTimes(3));
  expect(chatsStarted()).toBe(2);
});
