// What main hears of the main window's chat socket: reports from that window count toward the
// one connection state, a window that closes or crashes takes its socket's report with it, and
// reports from any other window are ignored.
import { EventEmitter } from "node:events";
import { beforeEach, describe, expect, it, vi } from "vitest";
// Each test starts its own main: one answers each channel once.
let { SignInState } = await import("../../src/main/sign-in");
let { followWindowSocket } = await import("../../src/main/window-reach");

const ipc = vi.hoisted(() => ({
  listeners: new Map<string, (event: { sender: unknown }, ...args: unknown[]) => void>(),
  handlers: new Map<string, () => unknown>(),
  mainWindow: null as unknown,
  sent: [] as [string, unknown][],
}));
vi.mock("electron", () => ({
  ipcMain: {
    on: (channel: string, listener: (event: { sender: unknown }, ...args: unknown[]) => void) =>
      ipc.listeners.set(channel, listener),
    handle: (channel: string, handler: () => unknown) => ipc.handlers.set(channel, handler),
  },
  shell: { openExternal: async () => undefined },
}));
vi.mock("../../src/main/windows", () => ({
  fromMainWindow: (sender: unknown) => sender === ipc.mainWindow,
  sendToMainWindow: ({ channel }: { channel: string }, value: unknown) =>
    ipc.sent.push([channel, value]),
}));

/** A page's web contents, as much as main follows of it. */
class Page extends EventEmitter {
  /** The page reports its chat socket's state to main. */
  report(state: unknown) {
    ipc.listeners.get("atlas:reach-report")?.({ sender: this }, state);
  }
}

function mainWithWindow() {
  const signIn = new SignInState();
  followWindowSocket(signIn);
  const page = new Page();
  ipc.mainWindow = page;
  return { signIn, page };
}

beforeEach(async () => {
  vi.resetModules();
  ({ SignInState } = await import("../../src/main/sign-in"));
  ({ followWindowSocket } = await import("../../src/main/window-reach"));
  ipc.listeners.clear();
  ipc.handlers.clear();
  ipc.sent = [];
  ipc.mainWindow = null;
});

describe("the main window's chat socket, as main hears it", () => {
  it("its socket opening reaches Atlas, and main tells the window", () => {
    const { signIn, page } = mainWithWindow();
    page.report("open");
    expect(signIn.reach).toBe("open");
    expect(ipc.sent).toContainEqual(["atlas:reach-changed", "open"]);
    expect(ipc.handlers.get("atlas:reach")?.()).toBe("open");
  });

  it("a window that closes takes its socket with it", () => {
    const { signIn, page } = mainWithWindow();
    page.report("open");
    page.emit("destroyed");
    expect(signIn.reach).toBe("reconnecting");
  });

  it("a window whose page crashed takes its socket with it", () => {
    const { signIn, page } = mainWithWindow();
    page.report("open");
    page.emit("render-process-gone");
    expect(signIn.reach).toBe("reconnecting");
  });

  it("a page reloaded in the same window reports afresh", () => {
    const { signIn, page } = mainWithWindow();
    page.report("open");
    page.report("connecting");
    expect(signIn.reach).toBe("reconnecting");
    page.report("open");
    expect(signIn.reach).toBe("open");
  });

  it("ignores reports from any other window, and anything that isn't a socket's state", () => {
    const { signIn, page } = mainWithWindow();
    new Page().report("open");
    expect(signIn.reach).toBe("unknown");
    page.report("wide open");
    expect(signIn.reach).toBe("unknown");
  });
});
