// Everything one command started, found and stopped when its run ends.
import { execFile } from "node:child_process";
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
