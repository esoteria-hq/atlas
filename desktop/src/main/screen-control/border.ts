// Persistent full-display active border while foreground screen control is active: reuses the
// ring-window flags (`setContentProtection(true)`, `enableLargerThanScreen: true`,
// `focusable: false`, `setIgnoreMouseEvents(true)`, `screen-saver` level) so Atlas screenshots
// never capture the ring and clicks pass straight through.
import { BrowserWindow, screen } from "electron";
import type { Bounds } from "../compose/capture-ring";

export interface BorderWindow {
  readonly id?: number;
  showInactive(): void;
  destroy(): void;
  isDestroyed(): boolean;
}

interface ScreenBorderPorts {
  displays(): Bounds[];
  createWindow(bounds: Bounds): BorderWindow | null;
}

const SCREEN_BORDER_PAGE = `<!doctype html><meta charset="utf-8"><style>
html,body{margin:0;height:100%;background:transparent;overflow:hidden}
.border{position:fixed;inset:0;box-sizing:border-box;border:4px solid rgba(255,107,53,.92);box-shadow:inset 0 0 0 2px rgba(255,255,255,.78),inset 0 0 18px rgba(255,107,53,.35);pointer-events:none;animation:pulse 2.4s ease-in-out infinite}
@keyframes pulse{0%,100%{opacity:.95}50%{opacity:.72}}
@media (prefers-reduced-motion:reduce){.border{animation:none;opacity:.92}}
</style><div class="border"></div>`;

export class ScreenControlBorder {
  private windows: BorderWindow[] = [];
  private visible = false;

  constructor(private readonly ports: ScreenBorderPorts) {}

  get shown(): boolean {
    return this.visible;
  }

  /** IDs of live border overlay windows so self-click exclusion ignores the click-through ring. */
  ownedWindowIds(): ReadonlySet<number> {
    const ids = new Set<number>();
    for (const win of this.windows) {
      if (!win.isDestroyed() && typeof win.id === "number") ids.add(win.id);
    }
    return ids;
  }

  show(): void {
    if (this.visible && this.windows.some((win) => !win.isDestroyed())) return;
    this.hide();
    this.visible = true;
    for (const bounds of this.ports.displays()) {
      try {
        const win = this.ports.createWindow(bounds);
        if (!win) continue;
        this.windows.push(win);
        win.showInactive();
      } catch {
        // Best-effort per display; keep going for other displays.
      }
    }
  }

  hide(): void {
    this.visible = false;
    const open = this.windows;
    this.windows = [];
    for (const win of open) {
      if (!win.isDestroyed()) win.destroy();
    }
  }
}

function borderWindow(bounds: Bounds): BrowserWindow {
  const window = new BrowserWindow({
    x: Math.round(bounds.x),
    y: Math.round(bounds.y),
    width: Math.round(bounds.width),
    height: Math.round(bounds.height),
    show: false,
    type: process.platform === "darwin" ? "panel" : "toolbar",
    frame: false,
    transparent: true,
    enableLargerThanScreen: true,
    hasShadow: false,
    resizable: false,
    movable: false,
    minimizable: false,
    maximizable: false,
    fullscreenable: false,
    skipTaskbar: true,
    focusable: false,
    acceptFirstMouse: false,
    webPreferences: { nodeIntegration: false, contextIsolation: true, sandbox: true },
  });
  window.setIgnoreMouseEvents(true);
  window.setContentProtection(true);
  window.setAlwaysOnTop(true, "screen-saver");
  window.setVisibleOnAllWorkspaces(true, {
    visibleOnFullScreen: true,
    skipTransformProcessType: true,
  });
  void window.loadURL(`data:text/html;charset=utf-8,${encodeURIComponent(SCREEN_BORDER_PAGE)}`);
  return window;
}

export function createScreenControlBorder(): ScreenControlBorder {
  return new ScreenControlBorder({
    displays: () => screen.getAllDisplays().map((display) => display.bounds),
    createWindow: borderWindow,
  });
}
