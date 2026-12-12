// A fake Electron for the capsule window (main/capsule.ts).
// A test file mocks "electron" with `electron` and reads `made` and `screens`.
import { vi } from "vitest";

export const made: FakeWindow[] = [];

export class FakeWindow {
  bounds = { x: 0, y: 0, width: 0, height: 0 };
  opacity = 1;
  ignoresMouse = false;
  /** Ignoring the mouse but forwarding its moves to the page. */
  forwards = false;
  protectedFromCapture = false;
  focusable = false;
  focused = false;
  /** Made with `show: false`, shown by `showInactive` and taken off by `hide`. */
  shown = false;
  readonly sent: { kind: string; closing?: boolean }[] = [];
  readonly channels: string[] = [];
  reloads = 0;
  private readonly heard = new Map<string, (...args: unknown[]) => void>();
  private readonly onceHeard = new Map<string, () => void>();
  webContents = {
    send: (channel: string, view: { kind: string; closing?: boolean }) => {
      this.channels.push(channel);
      if (channel === "capsule:view") this.sent.push(view);
    },
    on: (name: string, listener: (...args: unknown[]) => void) => {
      this.heard.set(name, listener);
    },
    reload: () => {
      this.reloads += 1;
      this.heard.get("did-start-loading")?.();
    },
    isDestroyed: () => false,
  };
  /** The renderer's process dies; Electron says so, then main gets a turn. */
  rendererDies() {
    this.heard.get("render-process-gone")?.({}, { reason: "crashed", exitCode: 11 });
    vi.advanceTimersByTime(0);
  }
  constructor(readonly options: { webPreferences?: { devTools?: boolean } } = {}) {
    made.push(this);
  }
  setAlwaysOnTop() {}
  setVisibleOnAllWorkspaces() {}
  setIgnoreMouseEvents(ignore: boolean, options?: { forward?: boolean }) {
    this.ignoresMouse = ignore;
    this.forwards = ignore && options?.forward === true;
  }
  setContentProtection(on: boolean) {
    this.protectedFromCapture = on;
  }
  setOpacity(opacity: number) {
    this.opacity = opacity;
  }
  getOpacity() {
    return this.opacity;
  }
  setBounds(bounds: FakeWindow["bounds"]) {
    this.bounds = bounds;
  }
  getBounds() {
    return this.bounds;
  }
  hide() {
    this.shown = false;
  }
  isVisible() {
    return this.shown;
  }
  /** The address of the page it loaded. */
  loaded: string | null = null;
  loadURL(url: string) {
    this.loaded = url;
    return Promise.resolve();
  }
  once(name: string, listener: () => void) {
    this.onceHeard.set(name, listener);
  }
  /** Its renderer drew its first frame: Electron says the window is ready to show. */
  readyToShow() {
    this.onceHeard.get("ready-to-show")?.();
    this.onceHeard.delete("ready-to-show");
  }
  showInactive() {
    this.shown = true;
  }
  setFocusable(on: boolean) {
    this.focusable = on;
  }
  focus() {
    this.focused = true;
  }
}

export const WORK_AREA = { x: 0, y: 25, width: 1440, height: 875 };
export const EXTERNAL = { x: 1440, y: 25, width: 1920, height: 1055 };
export type Area = typeof WORK_AREA;

/**
 * The built-in display alone unless a test plugs in another; the pointer stays on the built-in one.
 */
export const screens = { areas: [] as Area[] };
const overlap = (a: Area, b: Area) =>
  Math.max(0, Math.min(a.x + a.width, b.x + b.width) - Math.max(a.x, b.x)) *
  Math.max(0, Math.min(a.y + a.height, b.y + b.height) - Math.max(a.y, b.y));

export const electron = {
  // A user's install: its app data holds no developer file.
  app: { isPackaged: true, getPath: () => "/nonexistent/atlas-desktop" },
  BrowserWindow: FakeWindow,
  screen: {
    getCursorScreenPoint: () => ({ x: 700, y: 400 }),
    getDisplayNearestPoint: (point: { x: number; y: number }) => ({
      workArea:
        screens.areas.find(
          (area) => point.x >= area.x && point.x < area.x + area.width && point.y >= area.y,
        ) ?? WORK_AREA,
    }),
    getDisplayMatching: (rect: Area) => ({
      workArea:
        [...screens.areas].sort((a, b) => overlap(b, rect) - overlap(a, rect))[0] ?? WORK_AREA,
    }),
  },
};
