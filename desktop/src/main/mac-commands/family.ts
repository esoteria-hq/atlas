// Everything one command started, found and stopped when its run ends.
import { execFile, spawn } from "node:child_process";
import { errorCode } from "../../shared/narrow";

export async function stopFamily(root: number): Promise<void> {
  // Found before any is stopped: a child whose parent is stopped first loses its place in the tree.
  const family = await descendants(root);
  sigkill(-root);
  sigkill(root);
  for (const pid of family) sigkill(pid);
}

async function descendants(root: number): Promise<number[]> {
  const parents = new Map<number, number>();
  for (const line of (await ps(["-axo", "pid=,ppid="])).split("\n")) {
    const [pid, ppid] = line.trim().split(/\s+/).map(Number);
    if (pid && ppid !== undefined) parents.set(pid, ppid);
  }
  const family = new Set([root]);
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
  family.delete(root);
  return [...family];
}

function ps(args: string[]): Promise<string> {
  return new Promise((resolve) => {
    execFile(
      "/bin/ps",
      args,
      { maxBuffer: 64 * 1024 * 1024, windowsHide: true },
      (_error, stdout) => resolve(stdout ?? ""),
    );
  });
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

// $0 is the group's leader. It has 2 s to clean up and end before what it started is signalled
// again, then again until the group is empty, for about 10 s at most.
const STOP_WHAT_IS_LEFT = [
  "tries=0",
  'while [ "$tries" -lt 200 ]; do',
  "  sleep 0.05",
  "  tries=$((tries + 1))",
  '  [ "$tries" -lt 40 ] && kill -0 "$0" 2>/dev/null && continue',
  '  kill -TERM -- "-$0" 2>/dev/null || exit 0',
  "done",
].join("\n");

/** Ends what a signal to `leader`'s process group left running, on a Mac or Linux. One signal can
 * miss a program being started just then: macOS signals only what is in the group already (SIGKILL
 * too), and bash drops a SIGTERM that comes between its fork and the program's start. A shell of
 * its own does it, so it is done though Atlas quits meanwhile. */
export function stopWhatIsLeft(leader: number): void {
  spawn("/bin/bash", ["-c", STOP_WHAT_IS_LEFT, String(leader)], {
    detached: true,
    stdio: "ignore",
    windowsHide: true,
  })
    .on("error", (error) =>
      console.warn(`[processes] what ${leader} left wasn't stopped: ${error.message}`),
    )
    .unref();
}
