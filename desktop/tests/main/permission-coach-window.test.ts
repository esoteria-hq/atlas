// Tests the floating macOS permission-coach BrowserWindow's focus and post-drag activation handoff.
import { mkdirSync, mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterAll, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import type { GrantPorts } from "../../src/main/grants";
import { fromAtlas } from "./from-atlas";

type CoachWindowOptions = {
  focusable?: boolean;
  acceptFirstMouse?: boolean;
  type?: string;
};

type WorkspaceListener = (event: string, userInfo: Record<string, unknown>) => void;

const made: FakeCoachWindow[] = [];
const ipcOn = vi.hoisted(
  () =>
    new Map<
      string,
      (
        event: ReturnType<typeof fromAtlas<FakeCoachWindow["webContents"]>>,
        ...args: unknown[]
      ) => void
    >(),
);
const openedPaths = vi.hoisted(() => [] as string[]);
const workspaceSubs = vi.hoisted(() => new Map<number, { name: string; fn: WorkspaceListener }>());
const nextSubId = vi.hoisted(() => ({ value: 1 }));
const appOnce = vi.hoisted(() => new Map<string, () => void>());

class FakeCoachWindow {
  visible = false;
  destroyed = false;
  bounds = { x: 0, y: 0, width: 344, height: 158 };
  readonly drags: { file: string }[] = [];
  webContents = {
    send: () => undefined,
    isDestroyed: () => this.destroyed,
    startDrag: (item: { file: string }) => {
      this.drags.push({ file: item.file });
    },
  };
  constructor(readonly options: CoachWindowOptions) {
    made.push(this);
  }
  setAlwaysOnTop() {}
  setVisibleOnAllWorkspaces() {}
  on() {}
  once() {}
  loadURL() {
    return Promise.resolve();
  }
  loadFile() {
    return Promise.resolve();
  }
  isDestroyed() {
    return this.destroyed;
  }
  isVisible() {
    return this.visible;
  }
  showInactive() {
    this.visible = true;
  }
  hide() {
    this.visible = false;
  }
  destroy() {
    this.destroyed = true;
  }
  getBounds() {
    return { ...this.bounds };
  }
  setBounds(next: { x: number; y: number; width: number; height: number }) {
    this.bounds = { ...next };
  }
}

const fakeImage = {
  isEmpty: () => false,
  resize: () => fakeImage,
  addRepresentation: () => undefined,
};

vi.mock("electron", () => ({
  BrowserWindow: FakeCoachWindow,
  app: {
    isPackaged: false,
    getPath: () => "/nonexistent/atlas-desktop",
    getAppPath: () => "/nonexistent/atlas-app",
    getFileIcon: async () => fakeImage,
    on: () => undefined,
    once: (name: string, fn: () => void) => {
      appOnce.set(name, fn);
    },
    focus: () => undefined,
    relaunch: () => undefined,
    quit: () => undefined,
  },
  autoUpdater: { on: () => undefined },
  ipcMain: {
    on: (
      channel: string,
      listener: (
        event: ReturnType<typeof fromAtlas<FakeCoachWindow["webContents"]>>,
        ...args: unknown[]
      ) => void,
    ) => ipcOn.set(channel, listener),
    handle: () => undefined,
  },
  nativeImage: {
    createEmpty: () => fakeImage,
    createFromBitmap: () => fakeImage,
    createFromPath: () => fakeImage,
  },
  screen: {
    getCursorScreenPoint: () => ({ x: 500, y: 400 }),
    getDisplayMatching: () => ({ workArea: { x: 0, y: 25, width: 1440, height: 875 } }),
    getDisplayNearestPoint: () => ({ workArea: { x: 0, y: 25, width: 1440, height: 875 } }),
  },
  shell: {
    openPath: async (target: string) => {
      openedPaths.push(target);
      return "";
    },
  },
  systemPreferences: {
    subscribeWorkspaceNotification: (name: string, fn: WorkspaceListener) => {
      const id = nextSubId.value++;
      workspaceSubs.set(id, { name, fn });
      return id;
    },
    unsubscribeWorkspaceNotification: (id: number) => {
      workspaceSubs.delete(id);
    },
  },
}));

vi.mock("../../src/main/permission-coach/settings-bounds", () => ({
  findSystemSettingsBounds: async () => ({ x: 100, y: 80, width: 720, height: 640 }),
}));

vi.mock("../../src/main/windows", () => ({
  showMainWindow: () => undefined,
}));

const { startPermissionCoach } = await import("../../src/main/permission-coach/coach-window");

function makeGrants(): GrantPorts {
  return {
    platform: "darwin",
    micStatus: () => "granted",
    askMic: async () => undefined,
    helper: { grants: async () => null, restart: () => undefined },
    grantsNow: async () => ({
      accessibility: false,
      input_monitoring: false,
      screen_recording: false,
      meeting_audio: "not_asked",
      automation: {},
    }),
    openExternal: async () => undefined,
    clearSwitch: async () => undefined,
    fullDiskAccess: () => "prompt",
    folders: { state: async () => "granted", ask: async () => undefined },
    wait: async () => undefined,
    startSystemEvents: async () => undefined,
    askAutomation: async () => undefined,
    readOff: new Set(),
  };
}

function emitWorkspaceActivate(bundleId: string, pid: number) {
  const userInfo = {
    NSWorkspaceApplicationKey: `<NSRunningApplication: 0x1 (${bundleId} - ${pid}) LSASN:{hi=0x0;lo=0x1}>`,
  };
  for (const sub of workspaceSubs.values()) {
    if (sub.name === "NSWorkspaceDidActivateApplicationNotification") {
      sub.fn(sub.name, userInfo);
    }
  }
}

function requireCoachWindow(): FakeCoachWindow {
  const win = made[0];
  if (!win) throw new Error("expected permission coach BrowserWindow to be created");
  return win;
}

describe("permission coach window focus handoff", () => {
  const realPlatform = process.platform;
  const realAppPath = process.env.ATLAS_COACH_APP_PATH;
  let fakeAppDir = "";
  let coach: ReturnType<typeof startPermissionCoach>;

  beforeAll(() => {
    fakeAppDir = join(mkdtempSync(join(tmpdir(), "atlas-coach-")), "Atlas.app");
    mkdirSync(fakeAppDir);
    Object.defineProperty(process, "platform", { value: "darwin", configurable: true });
    process.env.ATLAS_COACH_APP_PATH = fakeAppDir;
    coach = startPermissionCoach(makeGrants());
  });

  beforeEach(() => {
    coach.stop();
    openedPaths.length = 0;
    for (const win of made) win.drags.length = 0;
  });

  afterAll(() => {
    appOnce.get("before-quit")?.();
    Object.defineProperty(process, "platform", { value: realPlatform, configurable: true });
    if (realAppPath === undefined) delete process.env.ATLAS_COACH_APP_PATH;
    else process.env.ATLAS_COACH_APP_PATH = realAppPath;
    if (fakeAppDir) rmSync(join(fakeAppDir, ".."), { recursive: true, force: true });
  });

  it("opens the floating coach as a non-focusable panel so clicking it cannot steal key focus", async () => {
    await coach.start(["full_disk_access"]);

    expect(made).toHaveLength(1);
    expect(made[0]?.options.type).toBe("panel");
    expect(made[0]?.options.acceptFirstMouse).toBe(true);
    expect(made[0]?.options.focusable).toBe(false);
  });

  it("returns frontmost focus to System Settings once macOS activates Atlas after a drag drop", async () => {
    await coach.start(["full_disk_access"]);
    const win = requireCoachWindow();

    emitWorkspaceActivate("ai.esoteria.atlas", process.pid);
    expect(openedPaths).toEqual([]);

    const startDrag = ipcOn.get("permission-coach:start-drag");
    expect(startDrag).toBeDefined();
    startDrag?.(fromAtlas(win.webContents, "permission-coach"));
    expect(win.drags).toEqual([{ file: fakeAppDir }]);

    emitWorkspaceActivate("com.apple.finder", process.pid + 1);
    expect(openedPaths).toEqual([]);

    emitWorkspaceActivate("ai.esoteria.atlas", process.pid);
    expect(openedPaths).toHaveLength(1);
    expect(openedPaths[0]).toMatch(/^\/System\/Applications\/System (Settings|Preferences)\.app$/);

    emitWorkspaceActivate("ai.esoteria.atlas", process.pid);
    expect(openedPaths).toHaveLength(1);
  });

  it("disarms the post-drag focus yield when the coach is dismissed", async () => {
    await coach.start(["screen_recording"]);
    const win = requireCoachWindow();

    ipcOn.get("permission-coach:start-drag")?.(fromAtlas(win.webContents, "permission-coach"));
    await coach.act({ kind: "dismiss" });

    emitWorkspaceActivate("ai.esoteria.atlas", process.pid);
    expect(openedPaths).toEqual([]);
  });

  it("hands focus back to System Settings for every coached macOS list permission", async () => {
    for (const key of [
      "accessibility",
      "input_monitoring",
      "screen_recording",
      "full_disk_access",
    ] as const) {
      openedPaths.length = 0;
      await coach.start([key]);
      const win = requireCoachWindow();
      ipcOn.get("permission-coach:start-drag")?.(fromAtlas(win.webContents, "permission-coach"));
      emitWorkspaceActivate("ai.esoteria.atlas", process.pid);
      expect(openedPaths, `expected System Settings reactivation after ${key} drag`).toHaveLength(
        1,
      );
    }
  });
});
