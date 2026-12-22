// What a coding job on this Mac left running outside its process group: a process that left the
// group and lost its parent, told apart by working in the job's folders with launchd as its parent.
import { execFile, execFileSync } from "node:child_process";
import { stopFamily, stopFamilyNow } from "../mac-commands/family";

/** Ends every stray of the job whose folders are really at `folders`, and all each one started. */
export async function stopStrays(folders: readonly string[]): Promise<void> {
  const [workingIn, parents] = await Promise.all([
    output("/usr/sbin/lsof", ["-a", "-d", "cwd", "-F", "pn"]),
    output("/bin/ps", ["-axo", "pid=,ppid="]),
  ]);
  const strays = straysOf(folders, workingIn, parents);
  if (strays.length > 0) await stopFamily(...strays);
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
  const strays = straysOf(folders, workingIn, parents);
  if (strays.length > 0) stopFamilyNow(...strays);
}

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
