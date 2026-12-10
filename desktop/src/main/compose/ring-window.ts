// The ring's window (old Atlas apps/desktop/src/main/dictation/capture-flash-window.ts): every flag
// is what keeps the ring from stealing focus, blocking a click or showing in the next picture.
import { BrowserWindow, screen } from "electron";
import { type Bounds, CaptureRing, RING_PAGE, type RingWindow, ringFrame } from "./capture-ring";

function frameFor(bounds: Bounds): Bounds {
  return ringFrame(bounds, screen.getDisplayMatching(bounds).bounds);
}

function ringWindow(bounds: Bounds): RingWindow {
  const window = new BrowserWindow({
    ...frameFor(bounds),
    show: false,
    // A panel is the only window that floats over another app's full-screen Space.
    type: process.platform === "darwin" ? "panel" : "toolbar",
    frame: false,
    transparent: true,
    // Without it macOS pushes a display-sized ring down under the menu bar, its bottom edge lost.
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
  void window.loadURL(`data:text/html;charset=utf-8,${encodeURIComponent(RING_PAGE)}`);
  return {
    setOpacity: (value) => window.setOpacity(value),
    setBounds: (next) => window.setBounds(frameFor(next)),
    hide: () => window.hide(),
    showInactive: () => window.showInactive(),
    destroy: () => window.destroy(),
    isDestroyed: () => window.isDestroyed(),
  };
}

export function createCaptureRing(): CaptureRing {
  return new CaptureRing({ createWindow: ringWindow });
}
