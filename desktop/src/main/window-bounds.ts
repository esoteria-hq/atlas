// The main window's size and place across launches (HIG launching: windows open where the rep
// left them): kept in desktop-state.json under `window`, restored only onto a display it still
// fits, else the window opens centred as it always did. Maximized and full screen come back too.
import { app, type BrowserWindow, type Rectangle, screen } from "electron";
import { readWindowBounds, writeWindowBounds } from "./desktop-state";

export interface WindowBounds extends Rectangle {
  maximized: boolean;
  fullScreen: boolean;
}

/** How much of a saved window must still be on a display for it to open there. */
const LEAST_VISIBLE = 100;
const SAVE_PAUSE_MS = 500;

/** `saved` as it may open now: on the work area it overlaps most (by at least 100x100), no
 * smaller than `least` and pulled wholly inside that work area; null when it fits on none. */
export function restoredBounds(
  saved: Rectangle,
  workAreas: readonly Rectangle[],
  least: { width: number; height: number },
): Rectangle | null {
  const area = workAreas
    .map((each) => ({ each, overlap: overlap(saved, each) }))
    .filter(({ overlap }) => overlap.width >= LEAST_VISIBLE && overlap.height >= LEAST_VISIBLE)
    .sort(
      (a, b) => b.overlap.width * b.overlap.height - a.overlap.width * a.overlap.height,
    )[0]?.each;
  if (!area) return null;
  const width = Math.min(Math.max(saved.width, least.width), area.width);
  const height = Math.min(Math.max(saved.height, least.height), area.height);
  return {
    x: Math.round(clamp(saved.x, area.x, area.x + area.width - width)),
    y: Math.round(clamp(saved.y, area.y, area.y + area.height - height)),
    width: Math.round(width),
    height: Math.round(height),
  };
}

/** Where the main window opens and how: null when nothing saved fits a display now. */
export function savedPlace(least: {
  width: number;
  height: number;
}): (Rectangle & Pick<WindowBounds, "maximized" | "fullScreen">) | null {
  const saved = readWindowBounds();
  if (!saved) return null;
  const areas = screen.getAllDisplays().map((display) => display.workArea);
  const placed = restoredBounds(saved, areas, least);
  return placed && { ...placed, maximized: saved.maximized, fullScreen: saved.fullScreen };
}

/** Saves the window's place as the rep moves and sizes it, and as it closes or Atlas quits; a
 * display taken away with the window on it brings the window back onto one still there. */
export function keepWindowBounds(
  win: BrowserWindow,
  least: { width: number; height: number },
  path?: string,
) {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const save = () => {
    clearTimeout(timer);
    if (win.isDestroyed()) return;
    try {
      writeWindowBounds(
        { ...win.getNormalBounds(), maximized: win.isMaximized(), fullScreen: win.isFullScreen() },
        path,
      );
    } catch {
      // Said in the log; the window opens where it was last saved.
    }
  };
  const later = () => {
    clearTimeout(timer);
    timer = setTimeout(save, SAVE_PAUSE_MS);
  };
  win.on("resize", later);
  win.on("move", later);
  win.on("close", save);
  app.on("before-quit", save);
  const rescue = () => {
    if (win.isDestroyed() || win.isFullScreen()) return;
    const bounds = win.getBounds();
    const areas = screen.getAllDisplays().map((display) => display.workArea);
    if (restoredBounds(bounds, areas, least)) return;
    const primary = screen.getPrimaryDisplay().workArea;
    win.setBounds(
      restoredBounds({ ...bounds, x: primary.x, y: primary.y }, [primary], least) ?? primary,
    );
    win.center();
  };
  screen.on("display-removed", rescue);
  win.on("closed", () => {
    clearTimeout(timer);
    app.off("before-quit", save);
    screen.off("display-removed", rescue);
  });
}

function overlap(a: Rectangle, b: Rectangle): { width: number; height: number } {
  return {
    width: Math.max(0, Math.min(a.x + a.width, b.x + b.width) - Math.max(a.x, b.x)),
    height: Math.max(0, Math.min(a.y + a.height, b.y + b.height) - Math.max(a.y, b.y)),
  };
}

const clamp = (value: number, low: number, high: number) => Math.min(Math.max(value, low), high);
