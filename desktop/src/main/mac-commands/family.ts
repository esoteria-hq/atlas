// Everything one command started, found and stopped when its run ends.
import { execFile, execFileSync, spawn } from "node:child_process";
import { setTimeout as pause } from "node:timers/promises";
import { errorCode } from "../../shared/narrow";

/** Ends `roots` and everything descended from them, with the process group each one leads, and
 * answers once those groups are empty, or after 2 s: one signal can miss a program being started
 * just then (`stopWhatIsLeft`). */
export async function stopFamily(...roots: number[]): Promise<void> {
  const family = familyOf(roots, await ps());
  const until = performance.now() + 2_000;
  let left = family.filter(endGroup);
  for (const pid of family) sigkill(pid);
  while (left.length > 0 && performance.now() < until) {
    await pause(10);
    left = left.filter(endGroup);
  }
}

/** The same for Atlas quitting: signalled before it returns, and what that missed is ended by
 * `stopWhatIsLeft`, which outlives Atlas. */
export function stopFamilyNow(...roots: number[]): void {
  const family = familyOf(roots, psNow());
  const left = family.filter(endGroup);
  for (const pid of family) sigkill(pid);
  for (const leader of left) stopWhatIsLeft(leader, "KILL");
}

// Found before any is stopped: a child whose parent is stopped first loses its place in the tree.
function familyOf(roots: readonly number[], listing: string): number[] {
  const parents = new Map<number, number>();
  for (const line of listing.split("\n")) {
    const [pid, ppid] = line.trim().split(/\s+/).map(Number);
    if (pid && ppid !== undefined) parents.set(pid, ppid);
  }
  const family = new Set(roots);
  let grew = true;
  while (grew) {
    grew = false;
    for (const [pid, ppid] of parents) {
      if (!family.has(pid) && family.has(ppid)) {
        family.add(pid);
        grew = true;
      }
    }
  }
  return [...family];
}

/** Kills the process group `pid` leads; false when it leads none, or none of it is left. */
function endGroup(pid: number): boolean {
  try {
    process.kill(-pid, "SIGKILL");
    return true;
  } catch {
    return false;
  }
}

const PS = ["-axo", "pid=,ppid="];

function ps(): Promise<string> {
  return new Promise((resolve) => {
    execFile("/bin/ps", PS, { maxBuffer: 64 * 1024 * 1024, windowsHide: true }, (_error, stdout) =>
      resolve(stdout ?? ""),
    );
  });
}

function psNow(): string {
  try {
    return execFileSync("/bin/ps", PS, {
      encoding: "utf8",
      stdio: ["ignore", "pipe", "ignore"],
      timeout: 5_000,
      windowsHide: true,
      maxBuffer: 64 * 1024 * 1024,
    });
  } catch {
    // The roots and the groups they lead are still ended.
    return "";
  }
}

/** Kills `target` (a process, or a process group as its negative id) at once. One already gone
 * (ESRCH) is nothing to do; any other refusal is logged, and the caller goes on. */
export function sigkill(target: number): void {
  try {
    process.kill(target, "SIGKILL");
  } catch (error) {
    const code = errorCode(error);
    if (code !== "ESRCH") console.warn(`[processes] ${target} wasn't killed: ${String(code)}`);
  }
}

// $0 is the group's leader, $1 the signal. A leader told to end (TERM) has 2 s to clean up first.
// Then the group is signalled again until it is empty, for about 10 s at most.
const STOP_WHAT_IS_LEFT = [
  "tries=0",
  'while [ "$tries" -lt 200 ]; do',
  "  sleep 0.05",
  "  tries=$((tries + 1))",
  '  [ "$1" = TERM ] && [ "$tries" -lt 40 ] && kill -0 "$0" 2>/dev/null && continue',
  '  kill "-$1" -- "-$0" 2>/dev/null || exit 0',
  "done",
].join("\n");

/** Ends what a signal to `leader`'s process group left running, on a Mac or Linux. One signal can
 * miss a program being started just then: macOS signals only what is in the group already (SIGKILL
 * too), and bash drops a SIGTERM that comes between its fork and the program's start. A shell of
 * its own does it, so it is done though Atlas quits meanwhile. */
export function stopWhatIsLeft(leader: number, signal: "TERM" | "KILL" = "TERM"): void {
  spawn("/bin/bash", ["-c", STOP_WHAT_IS_LEFT, String(leader), signal], {
    detached: true,
    stdio: "ignore",
    windowsHide: true,
  })
    .on("error", (error) =>
      console.warn(`[processes] what ${leader} left wasn't stopped: ${error.message}`),
    )
    .unref();
}
