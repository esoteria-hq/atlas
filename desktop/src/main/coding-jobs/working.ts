// Whether a process is at work in a project, told by where it works and what it has open: git
// holds a ref lock with the lock's file closed (through a hook, a reflog expiry, `update-ref
// --stdin`), so its lock alone can't say whether it is held.
import { execFile } from "node:child_process";
import { readdir, readlink } from "node:fs/promises";

/** Whether any process but Atlas's own has its working folder or an open file in one of `places`
 * (real paths); true when that can't be told, so nothing is taken for left behind. */
export async function workingIn(places: readonly string[]): Promise<boolean> {
  if (process.platform === "linux") return linuxWorkingIn(places);
  if (process.platform === "darwin") return macWorkingIn(places);
  return true;
}

async function linuxWorkingIn(places: readonly string[]): Promise<boolean> {
  const pids = (await readdir("/proc")).filter(
    (name) => /^\d+$/.test(name) && Number(name) !== process.pid,
  );
  const found = await Promise.all(
    pids.map(async (pid) => {
      if (inAny(await linkOrNull(`/proc/${pid}/cwd`), places)) return true;
      const fds = await readdir(`/proc/${pid}/fd`).catch(() => []);
      for (const fd of fds) {
        if (inAny(await linkOrNull(`/proc/${pid}/fd/${fd}`), places)) return true;
      }
      return false;
    }),
  );
  return found.includes(true);
}

async function macWorkingIn(places: readonly string[]): Promise<boolean> {
  // lsof answers 1 when some process couldn't be read, its output still whole.
  const listed = await new Promise<string>((done) => {
    execFile(
      "/usr/sbin/lsof",
      ["-n", "-P", "-w", "-F", "pn"],
      { maxBuffer: 256 * 1024 * 1024, windowsHide: true, timeout: 60_000 },
      (_error, stdout) => done(stdout ?? ""),
    );
  });
  if (!listed.trim()) return true;
  let pid = 0;
  for (const line of listed.split("\n")) {
    if (line.startsWith("p")) pid = Number(line.slice(1));
    else if (line.startsWith("n") && pid !== process.pid && inAny(line.slice(1), places)) {
      return true;
    }
  }
  return false;
}

async function linkOrNull(path: string): Promise<string | null> {
  try {
    return await readlink(path);
  } catch {
    return null;
  }
}

function inAny(path: string | null, places: readonly string[]): boolean {
  return path !== null && places.some((place) => path === place || path.startsWith(`${place}/`));
}
