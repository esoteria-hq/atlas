// Whether this Atlas runs from its own AppImage, the only Linux install that updates itself, and
// starting that AppImage again once this Atlas has ended
// (docs/adr/2026-12-03-atlas-ships-a-linux-appimage.md).
import { execFileSync, spawn } from "node:child_process";
import { chmodSync, renameSync, rmSync } from "node:fs";
import { sep } from "node:path/posix";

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

/** Run by bash: closes each descriptor past stdio, then runs its arguments. */
const CLOSE_THEN_START =
  'for fd in /proc/$$/fd/*; do fd=${fd##*/}; [ "$fd" -gt 2 ] && eval "exec $fd>&-"; done; exec "$@"';

/** Run by sh with Atlas's process id, then a program and its arguments: once that Atlas has ended
 * (a zombie has: a container started with `sleep infinity` reaps nothing), it runs the program
 * holding none of the descriptors it inherited from Atlas. Among them are the AppImage runtime's
 * keepalive pipe and the crash reporter's socket, which kept the old copy's mount, its deleted
 * file and its crash reporter running for as long as the new copy ran (live 2026-12-03). dash, the
 * sh of Debian and Ubuntu, can't close a descriptor past 9, so bash closes them where there is one. */
const WAIT_THEN_START = [
  'while read -r stat 2>/dev/null <"/proc/$0/stat"; do',
  '  case ${stat##*")"} in " Z "*) break ;; esac',
  "  sleep 0.2",
  "done",
  `command -v bash >/dev/null && exec bash -c '${CLOSE_THEN_START}' bash "$@"`,
  'exec "$@"',
].join("\n");

/** Starts `image` with `argv` once the process `pid` (this Atlas) has ended. Electron's relaunch
 * can't: its helper runs from the AppImage's mount, which goes when Atlas quits, so a shell outside
 * the mount waits instead. */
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

/** Puts the downloaded AppImage `update` in place of Atlas's own (its folder must be writable), and
 * when `relaunch` starts it once the process `pid` (this Atlas) has ended; says whether Atlas runs
 * from its own AppImage to replace. electron-updater instead deleted the old file first, started
 * the new copy from Atlas itself, or ran it and waited for it to end when not to relaunch. */
export function installAppImage(
  update: string,
  env: Readonly<Record<string, string | undefined>>,
  execPath: string,
  pid: number,
  relaunch: boolean,
): boolean {
  const image = ownAppImage(env, execPath);
  if (image === null) return false;
  // Beside the old file first, then renamed over it in one step: a move that fails leaves Atlas's
  // own AppImage in place, and the running copy keeps the file it opened.
  const next = `${image}.next`;
  execFileSync("mv", ["-f", update, next]);
  try {
    chmodSync(next, 0o755);
    renameSync(next, image);
  } catch (error) {
    rmSync(next, { force: true });
    throw error;
  }
  if (relaunch) startOnceEnded(image, [], pid);
  return true;
}
