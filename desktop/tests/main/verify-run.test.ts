// verify-atlas's say: only a verify run (the app started unpackaged with --atlas-verify) offers it on
// window.atlas, and it hands the words to Compose; a rep's Atlas never has it.
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AtlasBridge, PressOutcome } from "../../src/preload/bridge";

type SyncEvent = { returnValue?: unknown };
/** Main's IPC as the preload reaches it, both in this one process. */
const listeners = new Map<string, (event: SyncEvent) => void>();
const handlers = new Map<string, (event: unknown, ...args: unknown[]) => unknown>();
let packaged = false;
let exposed: AtlasBridge | undefined;
const exposedNow = () => exposed;

vi.mock("electron", () => ({
  app: {
    get isPackaged() {
      return packaged;
    },
  },
  ipcMain: {
    on: (channel: string, listener: (event: SyncEvent) => void) => listeners.set(channel, listener),
    handle: (channel: string, handler: (event: unknown, ...args: unknown[]) => unknown) =>
      handlers.set(channel, handler),
  },
  ipcRenderer: {
    sendSync: (channel: string) => {
      const event: SyncEvent = {};
      listeners.get(channel)?.(event);
      return event.returnValue;
    },
    invoke: async (channel: string, ...args: unknown[]) => {
      const handler = handlers.get(channel);
      if (!handler) throw new Error(`No handler registered for '${channel}'`);
      return handler({}, ...args);
    },
    send: () => undefined,
    on: () => undefined,
    off: () => undefined,
  },
  contextBridge: {
    exposeInMainWorld: (_key: string, api: AtlasBridge) => {
      exposed = api;
    },
  },
}));

/** Atlas started with `argv`: main serves the verify run's ask, Compose answering `answer`, then
 * the main window's preload builds window.atlas. */
async function started(
  argv: string[],
  answer: PressOutcome = { went: "press" },
  capsule?: import("../../src/main/verify-run").VerifyCapsule,
) {
  vi.resetModules();
  listeners.clear();
  handlers.clear();
  exposed = undefined;
  const said: string[] = [];
  const expectedApps: (string | undefined)[] = [];
  const { serveVerifyRun } = await import("../../src/main/verify-run");
  serveVerifyRun(
    async (words, expectedApp) => {
      said.push(words);
      expectedApps.push(expectedApp);
      return answer;
    },
    argv,
    capsule,
  );
  await import("../../src/preload/index");
  const bridge = exposedNow();
  if (!bridge) throw new Error("the preload exposed no window.atlas");
  const { ipcRenderer } = await import("electron");
  return { bridge, said, expectedApps, ipcRenderer };
}

const ELECTRON = ["/repo/desktop/node_modules/electron/dist/Electron", "--remote-debugging-port=9"];

describe("verify-atlas's say on window.atlas", () => {
  afterEach(() => {
    packaged = false;
  });

  it("isn't there without the switch, and main hears no words through it", async () => {
    const { bridge, ipcRenderer } = await started([...ELECTRON, "/repo/desktop"]);

    expect(bridge.verify).toBeUndefined();
    expect("verify" in bridge).toBe(false);
    await expect(ipcRenderer.invoke("atlas:verify-say", "approve")).rejects.toThrow();
  });

  it("isn't there on a packaged release, even started with the switch", async () => {
    packaged = true;

    const { bridge } = await started([
      "/Applications/Atlas.app/Contents/MacOS/Atlas",
      "--atlas-verify",
    ]);

    expect(bridge.verify).toBeUndefined();
  });

  it("on a verify run, hands the words to Compose and resolves with what they did", async () => {
    const outcome: PressOutcome = {
      went: "window",
      outcome: { kind: "refused", notice: "This one needs a click." },
      notice: "This one needs a click.",
    };
    const { bridge, said } = await started(
      [...ELECTRON, "--atlas-verify", "/repo/desktop"],
      outcome,
    );

    await expect(bridge.verify?.say("approve")).resolves.toEqual(outcome);
    expect(said).toEqual(["approve"]);
  });

  it("passes an expected front app through the verify bridge and rejects malformed app names", async () => {
    const { bridge, expectedApps, ipcRenderer } = await started([...ELECTRON, "--atlas-verify"]);

    await bridge.verify?.say("What is here?", "Google Chrome");
    expect(expectedApps).toEqual(["Google Chrome"]);
    await expect(ipcRenderer.invoke("atlas:verify-say", "What is here?", " ")).rejects.toThrow(
      "Expected app must be a non-empty name",
    );
    await expect(ipcRenderer.invoke("atlas:verify-say", "What is here?", 3)).rejects.toThrow(
      "Expected app must be a non-empty name",
    );
    expect(expectedApps).toEqual(["Google Chrome"]);
  });

  it("on a verify run, hands a view to the capsule window and reads it back; never off one", async () => {
    const shown: unknown[] = [];
    const state = {
      bounds: { x: 490, y: 818, width: 460, height: 82 },
      opacity: 1,
      view: "notice" as const,
      display: { x: 0, y: 25, width: 1440, height: 875 },
      press: null,
    };
    const capsule = { show: (view: unknown) => void shown.push(view), inspect: () => state };
    const { bridge } = await started(
      [...ELECTRON, "--atlas-verify", "/repo/desktop"],
      undefined,
      capsule,
    );

    await expect(bridge.verify?.capsuleShow({ kind: "notice", text: "Done." })).resolves.toEqual(
      state,
    );
    await expect(bridge.verify?.capsuleState()).resolves.toEqual(state);
    expect(shown).toEqual([{ kind: "notice", text: "Done." }]);

    const off = await started([...ELECTRON, "/repo/desktop"], undefined, capsule);
    expect(off.bridge.verify).toBeUndefined();
    await expect(
      off.ipcRenderer.invoke("atlas:verify-capsule-show", { kind: "hidden" }),
    ).rejects.toThrow();
    expect(shown).toHaveLength(1);
  });

  it("on a verify run, tells Atlas's window the capsule holds the words, as questions do (P-R199 c)", async () => {
    const holds: boolean[] = [];
    const capsule = {
      show: () => undefined,
      inspect: () => ({}) as never,
      holds: (on: boolean) => void holds.push(on),
    };
    const { bridge } = await started(
      [...ELECTRON, "--atlas-verify", "/repo/desktop"],
      undefined,
      capsule,
    );
    await bridge.verify?.capsuleHolds(true);
    await bridge.verify?.capsuleHolds(false);
    expect(holds).toEqual([true, false]);
  });
});
