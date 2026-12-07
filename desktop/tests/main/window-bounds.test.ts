// The main window opens where the rep left it, on a display it still fits, and never smaller than
// its least size or bigger than the display; what it saved survives desktop-state's other writes.
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import type { BrowserWindow } from "electron";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  readDesktopState,
  readWindowBounds,
  writeDesktopState,
  writeWindowBounds,
} from "../../src/main/desktop-state";
import { keepWindowBounds, restoredBounds } from "../../src/main/window-bounds";

vi.mock("electron", () => ({
  app: { on: () => undefined, off: () => undefined },
  screen: { on: () => undefined, off: () => undefined },
}));

const LEAST = { width: 840, height: 560 };
const LAPTOP = { x: 0, y: 25, width: 1440, height: 875 };
const MONITOR = { x: 1440, y: 0, width: 2560, height: 1415 };

describe("where the main window opens", () => {
  it("opens where it was left on a display still there", () => {
    const saved = { x: 1600, y: 100, width: 1400, height: 900 };
    expect(restoredBounds(saved, [LAPTOP, MONITOR], LEAST)).toEqual(saved);
  });

  it("opens centred as before when its display is gone", () => {
    const saved = { x: 1600, y: 100, width: 1400, height: 900 };
    expect(restoredBounds(saved, [LAPTOP], LEAST)).toBeNull();
  });

  it("opens centred when only a sliver of it is still on a display", () => {
    const saved = { x: 1380, y: 100, width: 1000, height: 700 };
    expect(restoredBounds(saved, [LAPTOP], LEAST)).toBeNull();
  });

  it("pulls a window hanging off the edge wholly onto the display", () => {
    const saved = { x: 1000, y: 600, width: 1000, height: 700 };
    expect(restoredBounds(saved, [LAPTOP], LEAST)).toEqual({
      x: 440,
      y: 200,
      width: 1000,
      height: 700,
    });
  });

  it("goes to the display it is mostly on", () => {
    const saved = { x: 1300, y: 100, width: 1000, height: 700 };
    expect(restoredBounds(saved, [LAPTOP, MONITOR], LEAST)?.x).toBe(1440);
  });

  it("is never smaller than its least size nor bigger than the display", () => {
    expect(restoredBounds({ x: 10, y: 40, width: 300, height: 200 }, [LAPTOP], LEAST)).toEqual({
      x: 10,
      y: 40,
      width: 840,
      height: 560,
    });
    expect(restoredBounds({ x: 0, y: 25, width: 3000, height: 2000 }, [LAPTOP], LEAST)).toEqual(
      LAPTOP,
    );
  });
});

describe("the saved place", () => {
  const directories: string[] = [];
  afterEach(() => {
    for (const directory of directories.splice(0)) rmSync(directory, { recursive: true });
  });
  const statePath = () => {
    const directory = mkdtempSync(join(tmpdir(), "atlas-state-"));
    directories.push(directory);
    return join(directory, "desktop-state.json");
  };

  it("keeps the window's place, maximized and full screen beside what onboarding saved", async () => {
    const path = statePath();
    writeDesktopState({ onboarded: true, grantsSeen: [] }, path);
    const bounds = { x: 20, y: 40, width: 1200, height: 780, maximized: true, fullScreen: false };
    writeWindowBounds(bounds, path);
    expect(readWindowBounds(path)).toEqual(bounds);
    expect((await readDesktopState(path)).onboarded).toBe(true);
  });

  it("reads nothing saved, or anything damaged, as no place", () => {
    const path = statePath();
    expect(readWindowBounds(path)).toBeNull();
    writeWindowBounds(
      { x: Number.NaN, y: 0, width: 10, height: 10, maximized: false, fullScreen: false },
      path,
    );
    expect(readWindowBounds(path)).toBeNull();
  });

  it.each([
    ["a list", [20, 40, 1200, 780]],
    ["a size that is text", { x: 20, y: 40, width: "1200", height: 780 }],
    ["no height", { x: 20, y: 40, width: 1200 }],
    ["no width", { x: 20, y: 40, width: 0, height: 780 }],
  ])("reads a place an older app saved as %s as no place", (_, window) => {
    const path = statePath();
    writeFileSync(path, JSON.stringify({ onboarded: true, window }));
    expect(readWindowBounds(path)).toBeNull();
  });

  // Live on the Windows dev VM 2026-12-05: the window's place, saved as Atlas relaunched while
  // another program held the file, threw out of its timer as an uncaught exception.
  it("a place that can't be saved is said in the log, never thrown", () => {
    const path = statePath();
    mkdirSync(path);
    const on = new Map<string, () => void>();
    const win = {
      on: (event: string, listener: () => void) => on.set(event, listener),
      isDestroyed: () => false,
      getNormalBounds: () => ({ x: 20, y: 40, width: 1200, height: 780 }),
      isMaximized: () => false,
      isFullScreen: () => false,
    };
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    keepWindowBounds(win as unknown as BrowserWindow, LEAST, path);
    expect(() => on.get("close")?.()).not.toThrow();
    expect(String(warn.mock.calls.at(-1)?.[0])).toContain("couldn't save window");
    warn.mockRestore();
  });
});
