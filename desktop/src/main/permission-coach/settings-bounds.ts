// Reads macOS System Settings' on-screen window frame without needing Accessibility or Screen
// Recording permission (kCGWindowOwnerName and kCGWindowBounds are readable via CoreGraphics).
import { execFile } from "node:child_process";
import { isRecord } from "../../shared/narrow";
import type { Rect } from "./controller";

const READ_BOUNDS_JXA = `
ObjC.import("CoreGraphics");
const list = ObjC.deepUnwrap(
  ObjC.castRefToObject(
    $.CGWindowListCopyWindowInfo(
      $.kCGWindowListOptionOnScreenOnly | $.kCGWindowListExcludeDesktopElements,
      0
    )
  )
);
const wins = Array.isArray(list)
  ? list
      .filter(
        (w) =>
          w &&
          w.kCGWindowLayer === 0 &&
          (w.kCGWindowOwnerName === "System Settings" ||
            w.kCGWindowOwnerName === "System Preferences") &&
          w.kCGWindowBounds &&
          w.kCGWindowBounds.Width >= 320 &&
          w.kCGWindowBounds.Height >= 260
      )
      .map((w) => w.kCGWindowBounds)
  : [];
wins.sort((a, b) => b.Width * b.Height - a.Width * a.Height);
JSON.stringify(wins[0] || null);
`.trim();

/** Returns the largest visible System Settings window bounds in global screen coordinates, or null
 * when System Settings isn't open on screen yet. */
export function findSystemSettingsBounds(): Promise<Rect | null> {
  if (process.platform !== "darwin") return Promise.resolve(null);
  return new Promise((resolve) => {
    execFile(
      "/usr/bin/osascript",
      ["-l", "JavaScript", "-e", READ_BOUNDS_JXA],
      { timeout: 1_500, windowsHide: true },
      (error, stdout) => {
        if (error) return resolve(null);
        try {
          const parsed: unknown = JSON.parse(stdout.trim());
          if (!isRecord(parsed)) return resolve(null);
          const x = Number(parsed["X"]);
          const y = Number(parsed["Y"]);
          const width = Number(parsed["Width"]);
          const height = Number(parsed["Height"]);
          if ([x, y, width, height].every(Number.isFinite)) {
            resolve({ x, y, width, height });
          } else {
            resolve(null);
          }
        } catch {
          resolve(null);
        }
      },
    );
  });
}
