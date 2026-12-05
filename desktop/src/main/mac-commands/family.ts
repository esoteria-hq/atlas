// Everything one command started, found and stopped when its run ends: its process group and every
// process still descended from it. A child that left the group and lost its parent can't be told
// apart from the Mac's other processes; it stays sealed in the box, and the CPU time limit each
// run's processes inherit ends it if it keeps working (`run.ts`).
import { execFile } from "node:child_process";

/** Stops every process of the run started as `root`. */
export async function stopFamily(root: number): Promise<void> {
  // Found before any is stopped: a child whose parent is stopped first loses its place in the tree.
  const family = await descendants(root);
  kill(-root);
  kill(root);
  for (const pid of family) kill(pid);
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

function kill(pid: number): void {
  try {
    process.kill(pid, "SIGKILL");
  } catch {
    // Already gone.
  }
}
