// This computer signing out (main/sign-in.ts `answerSignOut`).
import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { fromAtlas } from "./from-atlas";

const main = vi.hoisted(() => ({
  handlers: new Map<string, (event: { sender: unknown }, ...args: unknown[]) => unknown>(),
  done: [] as string[],
}));
vi.mock("electron", () => ({
  app: { relaunch() {}, quit() {} },
  shell: { openExternal: async () => undefined },
  ipcMain: {
    on: () => undefined,
    handle: (channel: string, handler: (event: { sender: unknown }) => unknown) =>
      main.handlers.set(channel, handler),
  },
}));
vi.mock("../../src/main/account", () => ({
  signOutHere: async () => void main.done.push("gateway"),
}));
vi.mock("../../src/main/connection", () => ({
  readConnection: () => ({ serverUrl: "https://dana.atlas.example.com", token: "dana-key" }),
  forgetToken: (path?: string) =>
    void main.done.push(
      path === "/nonexistent/client-here.json" ? "this computer's own key" : "key",
    ),
  saveConnection: () => undefined,
  signInServer: () => null,
  CLIENT_FILE: "/nonexistent/client.json",
  CLIENT_HERE_FILE: "/nonexistent/client-here.json",
}));

beforeAll(async () => {
  const { answerSignOut } = await import("../../src/main/sign-in");
  answerSignOut({
    deviceLine: Promise.resolve({ stop: () => void main.done.push("device line") }),
    updates: { state: () => ({ phase: "idle" }), installOnItsOwn: async () => null },
    forget: async () => void main.done.push("what the user left here"),
  });
});

beforeEach(() => {
  main.done = [];
});

describe("signing this computer out", () => {
  it("ends the key with the server, then forgets it and this computer's own key set aside", async () => {
    await main.handlers.get("atlas:sign-out")?.(fromAtlas({}));

    expect(main.done).toEqual(["gateway", "device line", "key", "this computer's own key"]);
  });

  it("forgets what the user left here when the window asks, as often as it asks", async () => {
    await main.handlers.get("atlas:sign-out-forget")?.(fromAtlas({}));
    await main.handlers.get("atlas:sign-out-forget")?.(fromAtlas({}));

    expect(main.done).toEqual(["what the user left here", "what the user left here"]);
  });
});
