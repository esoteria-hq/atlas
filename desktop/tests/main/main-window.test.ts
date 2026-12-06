// The main window (main/windows.ts) over a fake Electron.
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fromAtlas } from "./from-atlas";

type Options = { webPreferences?: { backgroundThrottling?: boolean; devTools?: boolean } };

const made: FakeWindow[] = [];
const updater = vi.hoisted(() => new Map<string, () => void>());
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
  /** The page it loaded: a URL, or the packaged file's path. */
  loaded: string | null = null;
  loadURL(url: string) {
    this.loaded = url;
    return Promise.resolve();
  }
  loadFile(path: string) {
    this.loaded = path;
    return Promise.resolve();
  }
}

const packaged = vi.hoisted(() => ({ is: false }));

vi.mock("electron", () => ({
  BrowserWindow: FakeWindow,
  app: {
    on() {},
    get isPackaged() {
      return packaged.is;
    },
    // A user's install: its app data holds no developer file.
    getPath: () => "/nonexistent/atlas-desktop",
  },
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
  screen: { getAllDisplays: () => [], on() {}, off() {} },
}));

describe("the main window", () => {
  beforeEach(() => {
    made.length = 0;
    packaged.is = false;
    vi.unstubAllEnvs();
    vi.resetModules();
  });

  it("loads the dev server's page only in development, never as a packaged Atlas", async () => {
    vi.stubEnv("ELECTRON_RENDERER_URL", "http://127.0.0.1:18977/");
    const { createMainWindow } = await import("../../src/main/windows");
    createMainWindow({ shown: false });
    packaged.is = true;
    createMainWindow({ shown: false });
    const [development, release] = made;

    expect(development?.loaded).toBe("http://127.0.0.1:18977/");
    expect(release?.loaded).toMatch(/renderer[\\/]index\.html$/);
  });

  it("opens the developer tools in development, never on a user's install", async () => {
    vi.stubEnv("ATLAS_DEVELOPER", "1");
    const { createMainWindow } = await import("../../src/main/windows");
    createMainWindow({ shown: false });
    packaged.is = true;
    createMainWindow({ shown: false });
    const [development, release] = made;

    expect(development?.options.webPreferences?.devTools).toBe(true);
    expect(release?.options.webPreferences?.devTools).toBe(false);
  });

  it("hides on close and keeps its timers running while hidden", async () => {
    const { createMainWindow } = await import("../../src/main/windows");
    createMainWindow();
    const [window] = made;
    if (!window) throw new Error("no window was made");
    window.handlers.get("close")?.({ preventDefault() {} });
    expect(window.hidden).toBe(true);
    // A hidden window's timers are throttled, and the notification claim loop runs in this page.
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

describe("the chat open in the main window", () => {
  it("is the one its page said, for its page alone; a call from any other page is ignored", async () => {
    const { answerMainWindow, chatOf, createMainWindow } = await import("../../src/main/windows");
    answerMainWindow();
    createMainWindow({ shown: false });
    const window = made.at(-1);
    if (!window) throw new Error("no window was made");
    const capsule = { send() {} };
    const openChat = (sender: unknown, session: unknown) =>
      heard.get("main-window:open-chat")?.(fromAtlas(sender), session);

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
