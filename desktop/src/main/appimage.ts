// Whether this Atlas runs from its own AppImage, and starting it again once this Atlas has ended
// (docs/adr/2026-12-03-atlas-ships-a-linux-appimage.md).
import { spawn } from "node:child_process";
import { chmodSync, copyFileSync, renameSync, rmSync } from "node:fs";
import { sep } from "node:path/posix";

/**
 * The AppImage Atlas runs from, or null. APPIMAGE alone can be left over from another AppImage that
 * started this one, so the running program must sit inside APPDIR too. */
export function ownAppImage(
  env: Readonly<Record<string, string | undefined>>,
  execPath: string,
): string | null {
  const image = env["APPIMAGE"];
  const mount = env["APPDIR"];
  if (!image || !mount) return null;
  return execPath.startsWith(mount.endsWith(sep) ? mount : mount + sep) ? image : null;
}

const CLOSE_THEN_START =
  'for fd in /proc/$$/fd/*; do fd=${fd##*/}; [ "$fd" -gt 2 ] && eval "exec $fd>&-"; done; exec "$@"';

// Inherited descriptors (the AppImage keepalive pipe, the crash reporter's socket) keep the old
// mount alive, and dash can't close one past 9, so bash closes them.
const WAIT_THEN_START = [
  'while read -r stat 2>/dev/null <"/proc/$0/stat"; do',
  '  case ${stat##*")"} in " Z "*) break ;; esac',
  "  sleep 0.2",
  "done",
  `command -v bash >/dev/null && exec bash -c '${CLOSE_THEN_START}' bash "$@"`,
  'exec "$@"',
].join("\n");

// Electron's relaunch can't: its helper runs from the AppImage's mount, which goes when Atlas
// quits.
function startOnceEnded(image: string, argv: readonly string[], pid: number): void {
  spawn("/bin/sh", ["-c", WAIT_THEN_START, String(pid), image, ...argv], {
    detached: true,
    stdio: "ignore",
  }).unref();
}

/** Starts Atlas's own AppImage again, with `argv`, once the process `pid` (this Atlas) has ended,
 * and says whether it will. */
export function reopenAppImage(
  env: Readonly<Record<string, string | undefined>>,
  execPath: string,
  argv: readonly string[],
  pid: number,
): boolean {
  const image = ownAppImage(env, execPath);
  if (image === null) return false;
  startOnceEnded(image, argv, pid);
  return true;
}

/** Puts the downloaded AppImage `update` in place of Atlas's own (its folder must be writable),
 * and with `relaunch` starts it once `pid` has ended; says whether there was one to replace. */
export function installAppImage(
  update: string,
  env: Readonly<Record<string, string | undefined>>,
  execPath: string,
  pid: number,
  relaunch: boolean,
): boolean {
  const image = ownAppImage(env, execPath);
  if (image === null) return false;
  // Copied next to the old file and renamed in one step, so a failed copy, chmod or rename leaves
  // both the running copy and the cached download intact for retries.
  const next = `${image}.next`;
  try {
    copyFileSync(update, next);
    chmodSync(next, 0o755);
    renameSync(next, image);
  } catch (error) {
    rmSync(next, { force: true });
    throw error;
  }
  try {
    rmSync(update, { force: true });
  } catch {
    /* Best-effort cleanup of the cached download once the new AppImage is in place. */
  }
  if (relaunch) startOnceEnded(image, [], pid);
  return true;
}
