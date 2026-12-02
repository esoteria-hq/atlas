// This computer signing out (main/sign-in.ts `answerSignOut`): its Device ends at the gateway, its
// device line stops and its key goes, and then what it kept of the user signing out (the log, crash
// reports not yet sent) goes too, so none of it reaches the next user's server.
import { beforeEach, describe, expect, it, vi } from "vitest";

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
  forgetToken: () => void main.done.push("key"),
  saveConnection: () => undefined,
  signInServer: () => null,
  CLIENT_FILE: "/nonexistent/client.json",
}));

beforeEach(() => {
  main.handlers.clear();
  main.done = [];
});

describe("signing this computer out", () => {
  it("forgets what this computer kept of the user once their key is gone", async () => {
    const { answerSignOut } = await import("../../src/main/sign-in");
    answerSignOut({
      deviceLine: Promise.resolve({ stop: () => void main.done.push("device line") }),
      updates: { state: () => ({ phase: "idle" }), installOnItsOwn: async () => null },
      forget: async () => void main.done.push("log and crash reports"),
    });

    await main.handlers.get("atlas:sign-out")?.({ sender: {} });

    expect(main.done).toEqual(["gateway", "device line", "key", "log and crash reports"]);
  });
});
