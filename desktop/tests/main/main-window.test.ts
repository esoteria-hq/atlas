// The main window (main/windows.ts) over a fake Electron: closing it hides it, and a hidden window
// keeps its page's timers running, so a card that needs the rep still notifies on time. Installing
// an update closes it for real, so Atlas can quit. Started at login, it waits unshown.
import { beforeEach, describe, expect, it, vi } from "vitest";
import { logsEdge } from "../../src/preload/edges/logs";

type Options = { webPreferences?: { backgroundThrottling?: boolean } };

const made: FakeWindow[] = [];
const updater = vi.hoisted(() => new Map<string, () => void>());
/** What main hears from windows, by channel. */
const heard = vi.hoisted(
  () => new Map<string, (event: { sender: unknown }, ...args: unknown[]) => unknown>(),
);

class FakeWindow {
  hidden = false;
  shown = false;
  readonly onceHandlers = new Map<string, () => void>();
  readonly handlers = new Map<string, (event: { preventDefault(): void }) => void>();
  reloads = 0;
  readonly pageHandlers = new Map<string, (...args: unknown[]) => void>();
  focused = false;
  readonly told: [string, unknown][] = [];
  webContents = {
    send: (channel: string, value: unknown) => {
      this.told.push([channel, value]);
    },
    isLoading: () => false,
    on: (name: string, handler: (...args: unknown[]) => void) => {
      this.pageHandlers.set(name, handler);
    },
    setWindowOpenHandler() {},
    reload: () => {
      this.reloads += 1;
    },
    isDestroyed: () => false,
  };
  constructor(readonly options: Options) {
    made.push(this);
  }
  once(name: string, handler: () => void) {
    this.onceHandlers.set(name, handler);
  }
  show() {
    this.shown = true;
  }
  maximize() {}
  setFullScreen() {}
  on(name: string, handler: (event: { preventDefault(): void }) => void) {
    this.handlers.set(name, handler);
  }
  isFullScreen() {
    return false;
  }
  hide() {
    this.hidden = true;
  }
  isDestroyed() {
    return false;
  }
  isMinimized() {
    return false;
  }
  focus() {
    this.focused = true;
  }
  loadURL() {
    return Promise.resolve();
  }
  loadFile() {
    return Promise.resolve();
  }
}

vi.mock("electron", () => ({
  BrowserWindow: FakeWindow,
  app: { on() {} },
  ipcMain: {
    on: (channel: string, listener: (event: { sender: unknown }, ...args: unknown[]) => unknown) =>
      heard.set(channel, listener),
    handle: (
      channel: string,
      handler: (event: { sender: unknown }, ...args: unknown[]) => unknown,
    ) => heard.set(channel, handler),
  },
  autoUpdater: { on: (name: string, handler: () => void) => updater.set(name, handler) },
  shell: { openExternal() {} },
  // The window's saved place (window-bounds.ts): no display, so it opens centred.
  screen: { getAllDisplays: () => [], on() {}, off() {} },
}));

describe("the main window", () => {
  beforeEach(() => {
    made.length = 0;
    // Each test its own windows.ts: an update's install leaves it quitting, for good.
    vi.resetModules();
  });

  it("hides on close and keeps its timers running while hidden", async () => {
    const { createMainWindow } = await import("../../src/main/windows");
    createMainWindow();
    const [window] = made;
    if (!window) throw new Error("no window was made");
    window.handlers.get("close")?.({ preventDefault() {} });
    expect(window.hidden).toBe(true);
    // The notification claim loop runs in this page: throttled, a hidden window's notices lag.
    expect(window.options.webPreferences?.backgroundThrottling).toBe(false);
  });

  it("shows once its first frame is ready, except when Atlas started at login", async () => {
    const { createMainWindow } = await import("../../src/main/windows");
    createMainWindow();
    createMainWindow({ shown: false });
    const [opened, atLogin] = made;
    if (!opened || !atLogin) throw new Error("no window was made");
    opened.onceHandlers.get("ready-to-show")?.();
    atLogin.onceHandlers.get("ready-to-show")?.();
    expect(opened.shown).toBe(true);
    expect(atLogin.shown).toBe(false);
  });

  it("reloads its page when the page's process dies, instead of staying blank", async () => {
    vi.useFakeTimers();
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    const { createMainWindow } = await import("../../src/main/windows");
    createMainWindow({ shown: false });
    const [window] = made;
    if (!window) throw new Error("no window was made");

    window.pageHandlers.get("render-process-gone")?.({}, { reason: "crashed", exitCode: 11 });
    vi.advanceTimersByTime(0);

    expect(window.reloads).toBe(1);
    warn.mockRestore();
    vi.useRealTimers();
  });

  it("closes for real when an update installs, so Atlas quits for the installer", async () => {
    const { createMainWindow } = await import("../../src/main/windows");
    createMainWindow();
    const [window] = made;
    if (!window) throw new Error("no window was made");
    updater.get("before-quit-for-update")?.();
    const preventDefault = vi.fn();
    window.handlers.get("close")?.({ preventDefault });
    expect(preventDefault).not.toHaveBeenCalled();
    expect(window.hidden).toBe(false);
  });
});

// The chat open in the main window names the run an error the window logs belongs to
// (main/beats.ts `beatErrors`): only the main window's own page may say which it is.
describe("the chat open in the main window", () => {
  it("is the one its page said, for its page alone; a call from any other page is ignored", async () => {
    const { answerMainWindow, chatOf, createMainWindow } = await import("../../src/main/windows");
    answerMainWindow();
    createMainWindow({ shown: false });
    const window = made.at(-1);
    if (!window) throw new Error("no window was made");
    const capsule = { send() {} };
    const openChat = (sender: unknown, session: unknown) =>
      heard.get("main-window:open-chat")?.({ sender }, session);

    openChat(window.webContents, "s-acme");
    openChat(capsule, "s-other");

    expect(chatOf(window.webContents as never)).toBe("s-acme");
    expect(chatOf(capsule as never)).toBeNull();
    expect(chatOf(null)).toBeNull();
    openChat(capsule, null);
    expect(chatOf(window.webContents as never)).toBe("s-acme");
    openChat(window.webContents, null);
    expect(chatOf(window.webContents as never)).toBeNull();
  });
});

// What main tells the user through the main window (how a send of the logs went) reaches them only
// while that window can show it; the caller says it some other way otherwise.
describe("telling the user through the main window", () => {
  beforeEach(() => vi.resetModules());
  const said = logsEdge.part.onSent;

  it("brings the window forward and tells its page", async () => {
    const { createMainWindow, showAndTellMainWindow } = await import("../../src/main/windows");
    createMainWindow({ shown: false });
    const window = made.at(-1);

    expect(showAndTellMainWindow(said, "Logs sent to Esoteria.")).toBe(true);
    expect(window?.shown).toBe(true);
    expect(window?.told).toEqual([["logs:sent", "Logs sent to Esoteria."]]);
  });

  it("can't while there is no main window, or the could-not-start window stands in for it", async () => {
    const windows = await import("../../src/main/windows");
    expect(windows.showAndTellMainWindow(said, "Logs sent to Esoteria.")).toBe(false);

    windows.createMainWindow({ shown: false });
    const window = made.at(-1);
    windows.standInForMainWindow({ showing: () => true, bringForward: () => undefined });

    expect(windows.showAndTellMainWindow(said, "Logs sent to Esoteria.")).toBe(false);
    expect(window?.shown).toBe(false);
    expect(window?.told).toEqual([]);
  });
});
