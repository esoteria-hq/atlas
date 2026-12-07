// A background ask (Find a time, Send the link, a check-in) starts a chat of its own; the same ask
// pressed again within a few seconds is the same press.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ASKED_AGAIN_MS } from "../../src/renderer/api";
import { askInBackground } from "../../src/renderer/app/session/start-session";
import { createSessionList, type SessionList } from "../../src/renderer/store/sessions";
import { EngineClient } from "../../src/shared/engine-client";
import { FakeEngine } from "./fake-engine";
import { engineDoes, wait } from "./open-session";

let engine: FakeEngine;
let client: EngineClient;
let sessions: SessionList;

beforeEach(async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  engine = new FakeEngine();
  vi.stubGlobal("WebSocket", engine.WebSocket);
  client = new EngineClient({
    address: async () => ({ url: "ws://engine.test/ws", token: "test" }),
  });
  sessions = createSessionList(client);
  await engineDoes(() => client.start());
  expect(client.state).toBe("open");
});

afterEach(() => {
  client.close();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const ASK = "Find a time with Dana next week";
const chatsStarted = () =>
  new Set(engine.paramsSent("prompt.submit").map(({ session_id }) => session_id)).size;

it("makes one chat when the same ask is pressed twice within a few seconds, and a new one after", async () => {
  const refresh = vi.spyOn(sessions, "refresh");
  const ask = () => askInBackground({ engine: client, sessions }, ASK, "Atlas is on it.");

  await engineDoes(() => expect(ask()).toBe(true));
  await engineDoes(() => expect(ask()).toBe(true));
  expect(refresh).toHaveBeenCalledTimes(2);
  expect(chatsStarted()).toBe(1);

  await wait(ASKED_AGAIN_MS + 1);
  await engineDoes(() => expect(ask()).toBe(true));
  expect(refresh).toHaveBeenCalledTimes(3);
  expect(chatsStarted()).toBe(2);
});
