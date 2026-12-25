// This computer signing out (main/sign-in.ts `answerSignOut`).
import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import type { NotForgotten } from "../../src/preload/bridge";
import { fromAtlas } from "./from-atlas";

const main = vi.hoisted(() => ({
  handlers: new Map<string, (event: { sender: unknown }, ...args: unknown[]) => unknown>(),
  done: [] as string[],
  failing: null as string | null,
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
  signOutHere: async (server: { serverUrl: string } | null) =>
    void main.done.push(`sign-out at ${server?.serverUrl}`),
}));
vi.mock("../../src/main/connection", () => ({
  readConnection: (path?: string) =>
    path === "/nonexistent/client-here.json"
      ? { serverUrl: "http://127.0.0.1:8700", token: "own-key", selfHosted: true }
      : { serverUrl: "http://192.168.1.20:8700", token: "mini-key", selfHosted: true },
  forgetToken: (path?: string) =>
    void main.done.push(
      path === "/nonexistent/client-here.json" ? "this computer's own key" : "key",
    ),
  saveConnection: () => undefined,
  removeSavedClient: () => undefined,
  signInServer: () => null,
  CLIENT_FILE: "/nonexistent/client.json",
  CLIENT_HERE_FILE: "/nonexistent/client-here.json",
}));

const part = (name: NotForgotten) => async () => {
  main.done.push(name);
  if (main.failing === name) throw new Error(`EACCES: ${name}`);
};
const EVERY_PART = [
  "glances",
  "meetings",
  "browser storage",
  "dictation settings",
  "log",
  "crash reports",
];

beforeAll(async () => {
  const { answerSignOut } = await import("../../src/main/sign-in");
  answerSignOut({
    deviceLine: Promise.resolve({ stop: () => void main.done.push("device line") }),
    updates: { state: () => ({ phase: "idle" }), installOnItsOwn: async () => null },
    sendMeetings: async () => void main.done.push("meetings sent"),
    forget: {
      glances: part("glances"),
      meetings: part("meetings"),
      "browser storage": part("browser storage"),
      "dictation settings": part("dictation settings"),
      log: part("log"),
      "crash reports": part("crash reports"),
    },
  });
});

beforeEach(() => {
  main.done = [];
  main.failing = null;
});

describe("signing this computer out", () => {
  it("sends the meetings first, then ends the key with the Atlas it uses and forgets it", async () => {
    await main.handlers.get("atlas:sign-out")?.(fromAtlas({}));

    expect(main.done.slice(0, 4)).toEqual([
      "meetings sent",
      "sign-out at http://192.168.1.20:8700",
      "device line",
      "key",
    ]);
  });

  it("deletes this computer's own key set aside from this computer only, never ending it at its own Atlas", async () => {
    await main.handlers.get("atlas:sign-out")?.(fromAtlas({}));

    expect(main.done).toContain("this computer's own key");
    expect(main.done).not.toContain("sign-out at http://127.0.0.1:8700");
  });

  it("forgets what the user left here when the window asks, as often as it asks", async () => {
    expect(await main.handlers.get("atlas:sign-out-forget")?.(fromAtlas({}))).toEqual([]);
    expect(await main.handlers.get("atlas:sign-out-forget")?.(fromAtlas({}))).toEqual([]);

    expect(main.done).toEqual([...EVERY_PART, ...EVERY_PART]);
  });

  it("a part that can't be deleted leaves the rest to go, and says which stayed", async () => {
    main.failing = "meetings";
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);

    const left = await main.handlers.get("atlas:sign-out-forget")?.(fromAtlas({}));

    expect(left).toEqual(["meetings"]);
    expect(main.done).toEqual(EVERY_PART);
    expect(warn).toHaveBeenCalledWith(expect.stringContaining("EACCES: meetings"));
    warn.mockRestore();
  });
});
