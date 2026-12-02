// What `up` sets up before a run starts: the run's folders, a free port, and the desktop build,
// skipped while the last one still matches what `desktop/` holds; and whether the app then said it
// couldn't start, which `doctor` fails on.
import { spawn, spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import {
  closeSync,
  existsSync,
  fstatSync,
  mkdirSync,
  openSync,
  readFileSync,
  readdirSync,
  statSync,
  symlinkSync,
  writeFileSync,
} from "node:fs";
import { createServer } from "node:net";
import { basename, join } from "node:path";

/** A run's `evidence/` and `logs/` in its folder `dir`. With `shared` (the folder the Linux
 * container shares with the Mac) they live there and `dir` links to them, so they reach the Mac
 * while the profile stays on the container's own disk, where SQLite keeps every write (it lost
 * them on the shared folder, infra/verify-linux/README.md). */
export function runFolders(dir, shared) {
  // A kept run's profile lives elsewhere, so nothing has made its folder yet.
  mkdirSync(dir, { recursive: true });
  for (const name of ["evidence", "logs"]) {
    const folder = shared ? join(shared, basename(dir), name) : join(dir, name);
    mkdirSync(folder, { recursive: true });
    if (shared) symlinkSync(folder, join(dir, name));
  }
}

// What the desktop build writes or installs, never what it reads.
const NOT_READ = new Set([
  "node_modules",
  "out",
  "dist",
  ".build",
  "bin",
  "obj",
  ".vite",
]);
const STAMP = join("out", ".verify-build.json");

// Paths relative to `desktop/`, so the Mac and the container (which mounts it elsewhere) agree.
function listRead(desktop, dir, into) {
  for (const entry of readdirSync(join(desktop, dir), { withFileTypes: true })) {
    if (NOT_READ.has(entry.name)) continue;
    const path = join(dir, entry.name);
    if (entry.isDirectory()) listRead(desktop, path, into);
    else {
      const { size, mtimeMs } = statSync(join(desktop, path));
      into.push(`${path}\t${size}\t${mtimeMs}`);
    }
  }
  return into;
}

/** Every file the build reads, by path, size and time, as one digest: a file added, edited or
 * deleted changes it, whatever the clock that stamped it (the Mac's files against the container's
 * clock, which can run ahead). */
export function readFingerprint(desktop) {
  return createHash("sha256")
    .update(listRead(desktop, "", []).sort().join("\n"))
    .digest("hex");
}

/** True when `up` built `desktop/out` from exactly the files `desktop/` holds now. */
export function desktopBuildCurrent(desktop) {
  const stamp = join(desktop, STAMP);
  if (!existsSync(stamp)) return false;
  const { fingerprint } = JSON.parse(readFileSync(stamp, "utf8"));
  return fingerprint === readFingerprint(desktop);
}

/** Records a build that succeeded from the files `fingerprint` (read as it started) names. */
export function markDesktopBuilt(desktop, fingerprint) {
  writeFileSync(join(desktop, STAMP), JSON.stringify({ fingerprint }));
}

/** Builds `desktop` unless `skip` or the last build is current. Resolves to "built", "current" or
 * "skipped"; rejects when the build fails or can't start, its output in `log`. */
export function buildDesktop(desktop, log, skip) {
  if (skip) return Promise.resolve("skipped");
  if (desktopBuildCurrent(desktop)) return Promise.resolve("current");
  const fingerprint = readFingerprint(desktop);
  const out = openSync(log, "a");
  let child;
  try {
    child = spawn("bun", ["run", "--cwd", desktop, "build"], {
      stdio: ["ignore", out, out],
    });
  } finally {
    // The build holds its own copy.
    closeSync(out);
  }
  return new Promise((done, failed) => {
    child.once("error", failed);
    child.once("exit", (code) => {
      if (code !== 0)
        return failed(new Error(`the desktop build exited ${code}`));
      markDesktopBuilt(desktop, fingerprint);
      done("built");
    });
  });
}

/** Runs one set-up command to its end, its output added to `log`. Null when it worked, else the
 * last line it wrote there (often the cause), or "" when it wrote nothing. */
export function setUpStep(cmd, cmdArgs, { cwd, env, log, input }) {
  const out = openSync(log, "a");
  const from = fstatSync(out).size;
  let result;
  try {
    result = spawnSync(cmd, cmdArgs, {
      cwd,
      env,
      input,
      stdio: [input ? "pipe" : "ignore", out, out],
    });
  } finally {
    closeSync(out);
  }
  if (result.status === 0) return null;
  return readFileSync(log).subarray(from).toString().trim().split("\n").at(-1);
}

// The line every failed start writes, whatever failed it (main threw, the main window's page
// didn't load, never mounted or kept dying): desktop/src/main/startup-recovery.ts, `fail`.
const FAILED_START = "[startup] Atlas couldn't start: ";

/** What the app said for each start that failed, as the could-not-start window says it: the
 * reason and its detail, without the stack. None for a log that doesn't exist (yet). The main
 * window's page still answers the driver then, hidden behind that window, so only this tells. */
export function failedStarts(log) {
  if (!existsSync(log)) return [];
  const lines = readFileSync(log, "utf8").split("\n");
  return lines.flatMap((line, at) => {
    if (!line.startsWith(FAILED_START)) return [];
    const said = [line.slice(FAILED_START.length)];
    // The detail runs to its stack, a blank line, or the next tagged line.
    for (const next of lines.slice(at + 1)) {
      if (!next || /^\s+at /.test(next) || next.startsWith("[")) break;
      said.push(next);
    }
    return [said.join("\n")];
  });
}

export function freePort() {
  return new Promise((done, failed) => {
    const server = createServer();
    server.once("error", failed);
    server.listen(0, "127.0.0.1", () => {
      const { port } = server.address();
      server.close(() => done(port));
    });
  });
}
