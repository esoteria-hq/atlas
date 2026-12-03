// Whether this Atlas runs from its own AppImage, the only Linux install that updates itself
// (docs/adr/2026-12-03-atlas-ships-a-linux-appimage.md).
import { spawn } from "node:child_process";
import { sep } from "node:path";

/** The AppImage Atlas runs from, or null. The AppImage runtime sets APPIMAGE and mounts the image
 * at APPDIR; APPIMAGE alone can be left over from another AppImage that started this one (a
 * terminal or editor running as one), so the running program must sit inside APPDIR too. */
export function ownAppImage(
  env: Readonly<Record<string, string | undefined>>,
  execPath: string,
): string | null {
  const image = env["APPIMAGE"];
  const mount = env["APPDIR"];
  if (!image || !mount) return null;
  return execPath.startsWith(mount.endsWith(sep) ? mount : mount + sep) ? image : null;
}

const WAIT_THEN_START = 'while kill -0 "$0" 2>/dev/null; do sleep 0.2; done; exec "$@"';

/** Starts Atlas's own AppImage again, with `argv`, once the process `pid` (this Atlas) has ended,
 * and says whether it will. Electron's relaunch can't: its helper runs from the AppImage's mount,
 * which goes when Atlas quits, so a shell outside the mount waits instead. */
export function reopenAppImage(
  env: Readonly<Record<string, string | undefined>>,
  execPath: string,
  argv: readonly string[],
  pid: number,
): boolean {
  const image = ownAppImage(env, execPath);
  if (image === null) return false;
  spawn("/bin/sh", ["-c", WAIT_THEN_START, String(pid), image, ...argv], {
    detached: true,
    stdio: "ignore",
  }).unref();
  return true;
}
