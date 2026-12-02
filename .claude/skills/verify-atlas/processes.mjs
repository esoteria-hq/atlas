// A run's processes: whether one is alive, and stopping one with everything it started.
import { spawnSync } from "node:child_process";

export const alive = (pid) => {
  try {
    process.kill(pid, 0);
    return true;
  } catch {
    return false;
  }
};

export async function stopGroup(pid) {
  if (!pid || !alive(pid)) return;
  // A process that leads no group of its own (the app Sign out relaunched) is stopped with what
  // it started (its native helper), found before it goes, since they outlive it otherwise.
  const family = [pid, ...descendants(pid)];
  const signal = (name) => {
    try {
      process.kill(-pid, name);
    } catch {
      for (const each of family) {
        try {
          process.kill(each, name);
        } catch {
          // Gone already.
        }
      }
    }
  };
  signal("SIGTERM");
  const until = Date.now() + 8000;
  while (alive(pid) && Date.now() < until)
    await new Promise((r) => setTimeout(r, 200));
  if (family.some(alive)) signal("SIGKILL");
}

// Atlas's own quit stops its device line, a recording and the native helper before it goes.
const QUIT_MS = 15_000;

/** Quits the app `pid` as the system asks an app to: SIGTERM to that process alone, which Electron
 * turns into its own quit on Mac and Linux (before-quit, the windows closed, will-quit), so a
 * restart passes through what a real quit does. Signalling its group as well would kill the GPU
 * and renderer helpers under a quit still running, which crashes it. Anything of the app's left
 * after QUIT_MS is stopped with SIGKILL. */
export async function quitApp(pid) {
  if (!pid || !alive(pid)) return;
  const family = [pid, ...descendants(pid)];
  try {
    process.kill(pid, "SIGTERM");
  } catch {
    return;
  }
  const until = Date.now() + QUIT_MS;
  while (family.some(alive) && Date.now() < until)
    await new Promise((r) => setTimeout(r, 200));
  for (const each of family.filter(alive)) {
    try {
      process.kill(each, "SIGKILL");
    } catch {
      // Gone already.
    }
  }
}

/** The test copy of the app now listening on the run's DevTools port: Sign out relaunches the app
 * outside the process group `up` started, keeping its arguments and so the port. Only a process
 * started with this run's `--atlas-verify` arguments counts, never whatever else holds the port. */
export function relaunched(state) {
  if (!state.cdpPort) return [];
  const found = spawnSync("lsof", ["-ti", `tcp:${state.cdpPort}`, "-sTCP:LISTEN"], {
    encoding: "utf8",
  });
  return (found.stdout ?? "")
    .split("\n")
    .map(Number)
    .filter(Boolean)
    .filter((pid) => {
      const args =
        spawnSync("ps", ["-ww", "-o", "args=", "-p", String(pid)], { encoding: "utf8" }).stdout ??
        "";
      return (
        args.includes("--atlas-verify") &&
        args.includes(`--remote-debugging-port=${state.cdpPort}`)
      );
    });
}

/** Every process `pid` started, and theirs. */
function descendants(pid) {
  const found = spawnSync("pgrep", ["-P", String(pid)], { encoding: "utf8" });
  const children = (found.stdout ?? "").split("\n").map(Number).filter(Boolean);
  return children.flatMap((child) => [child, ...descendants(child)]);
}
