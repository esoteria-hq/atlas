// What a coding job on this Mac left running outside its process group: a process it started that
// left the group and lost its parent (a server started with `setsid`, a daemon that forked twice)
// and so isn't found by its family (`../mac-commands/family.ts`). It is told apart from the Mac's
// other processes by working in the job's folder or its temporary folder with launchd as its
// parent, which no process the user started from a shell or an app has; it is ended with the job, whatever ended it
// (.scratch/coding-agents/issues/28-the-mac-box-holds.md).
import { execFile, execFileSync } from "node:child_process";

/** Ends every stray of the job whose folders are really at `folders`. */
export async function stopStrays(folders: readonly string[]): Promise<void> {
  const [workingIn, parents] = await Promise.all([
    output("/usr/sbin/lsof", ["-a", "-d", "cwd", "-F", "pn"]),
    output("/bin/ps", ["-axo", "pid=,ppid="]),
  ]);
  for (const pid of straysOf(folders, workingIn, parents)) kill(pid);
}

/** The same before returning, for Atlas quitting. */
export function stopStraysNow(folders: readonly string[]): void {
  const now = (program: string, args: string[]) => {
    try {
      return execFileSync(program, args, {
        encoding: "utf8",
        stdio: ["ignore", "pipe", "ignore"],
        timeout: 5_000,
        windowsHide: true,
        maxBuffer: 64 * 1024 * 1024,
      });
    } catch (error) {
      // lsof answers 1 when some process couldn't be read, its output still whole.
      return error instanceof Error && "stdout" in error && typeof error.stdout === "string"
        ? error.stdout
        : "";
    }
  };
  const workingIn = now("/usr/sbin/lsof", ["-a", "-d", "cwd", "-F", "pn"]);
  const parents = now("/bin/ps", ["-axo", "pid=,ppid="]);
  for (const pid of straysOf(folders, workingIn, parents)) kill(pid);
}

/** The processes whose working folder is in one of `folders` (from lsof's `-F pn` lines) and
 * whose parent is launchd (from ps's `pid ppid` lines). */
function straysOf(folders: readonly string[], workingIn: string, parents: string): number[] {
  const parentOf = new Map<number, number>();
  for (const line of parents.split("\n")) {
    const [pid, ppid] = line.trim().split(/\s+/).map(Number);
    if (pid && ppid !== undefined) parentOf.set(pid, ppid);
  }
  const found: number[] = [];
  let pid = 0;
  for (const line of workingIn.split("\n")) {
    if (line.startsWith("p")) pid = Number(line.slice(1));
    else if (
      line.startsWith("n") &&
      folders.some((folder) => within(line.slice(1), folder)) &&
      parentOf.get(pid) === 1
    ) {
      found.push(pid);
    }
  }
  return found.filter((each) => each > 1 && each !== process.pid);
}

function within(path: string, folder: string): boolean {
  return path === folder || path.startsWith(`${folder}/`);
}

function output(program: string, args: string[]): Promise<string> {
  return new Promise((resolve) => {
    execFile(program, args, { maxBuffer: 64 * 1024 * 1024, windowsHide: true }, (_error, stdout) =>
      resolve(stdout ?? ""),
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
