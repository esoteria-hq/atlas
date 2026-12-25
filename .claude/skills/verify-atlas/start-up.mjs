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
  renameSync,
  rmSync,
  statSync,
  symlinkSync,
  utimesSync,
  writeFileSync,
} from "node:fs";
import { createServer } from "node:net";
import { homedir } from "node:os";
import { basename, dirname, join, relative, resolve } from "node:path";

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
const STAMP_NAME = ".verify-build.json";
const STAMP = join("out", STAMP_NAME);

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

const IMPORTED = /["'`(]((?:\.\.\/)+[^"'`()\s]+)["'`)]/g;
const CODE = /\.(?:[cm]?[jt]sx?|css|html)$/;

/** The engine's and cloud computer's files that the desktop's code at `paths` imports, by a path
 * out of `desktop/`. */
function importedOutside(desktop, paths) {
  const outside = new Set();
  for (const path of paths.filter((each) => CODE.test(each)))
    for (const [, named] of readFileSync(join(desktop, path), "utf8").matchAll(IMPORTED)) {
      const file = relative(desktop, resolve(desktop, dirname(path), named));
      if (file.startsWith("..") && statSync(join(desktop, file), { throwIfNoEntry: false })?.isFile())
        outside.add(file);
    }
  return [...outside].sort();
}

/** Every file the build reads, by path, size and time, as one digest: a file added, edited or
 * deleted changes it, whatever the clock that stamped it (the Mac's files against the container's
 * clock, which can run ahead). */
export function readFingerprint(desktop) {
  const read = listRead(desktop, "", []).sort();
  for (const path of importedOutside(desktop, read.map((line) => line.split("\t")[0]))) {
    const { size, mtimeMs } = statSync(join(desktop, path));
    read.push(`${path}\t${size}\t${mtimeMs}`);
  }
  return createHash("sha256").update(read.join("\n")).digest("hex");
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

// What the build reads from its environment (electron.vite.config.ts, brand-font.ts, Vite's own).
const BUILD_ENV = /^(?:ATLAS_DESKTOP_VERSION|ATLAS_SATOSHI.*|(?:MAIN_|PRELOAD_|RENDERER_)?VITE_.*|NODE_ENV)$/;
const KEPT_BUILDS = 10;
const FILES_NAME = ".verify-files.txt";
// What a build says when it couldn't fetch the brand's font and used another (brand-font.ts).
const FONT_MISSING = "building with Hanken Grotesk";

/** The version of each package `package.json` names that is installed, which `bun.lock` alone
 * doesn't tell: a checkout can pull a new lockfile and not install from it yet. */
function installedVersions(desktop) {
  const read = (path) => {
    const file = join(desktop, path);
    return existsSync(file) ? JSON.parse(readFileSync(file, "utf8")) : {};
  };
  const { dependencies, devDependencies } = read("package.json");
  return Object.keys({ ...dependencies, ...devDependencies })
    .sort()
    .map((name) => `${name} ${read(join("node_modules", name, "package.json")).version}`)
    .join("\n");
}

/** What a build of `desktop` comes from, by content, so two checkouts holding the same files agree:
 * every file under `desktop/`, each file outside it that one of those imports, the packages
 * installed, the environment the build reads, and the platform. */
export function buildKey(desktop, env = process.env) {
  const digest = createHash("sha256");
  const add = (name, bytes) => digest.update(`${name}\0${bytes.length}\0`).update(bytes);
  add("platform", `${process.platform} ${process.arch} ${process.version}`);
  add("packages", installedVersions(desktop));
  for (const name of Object.keys(env).filter((each) => BUILD_ENV.test(each)).sort())
    add(`env ${name}`, env[name]);
  const paths = listRead(desktop, "", []).map((line) => line.split("\t")[0]).sort();
  for (const path of [...paths, ...importedOutside(desktop, paths)])
    add(path, readFileSync(join(desktop, path)));
  return digest.digest("hex");
}

/** Where this computer's checkouts share their builds, or null where they don't: on CI a pull
 * request's build must never reach another's run, and fonts given by folder aren't in the key. */
export function sharedBuilds(env = process.env) {
  if (env.CI || env.ATLAS_SATOSHI_FONTS_DIR) return null;
  return env.ATLAS_VERIFY_BUILDS || join(homedir(), ".cache", "atlas-verify", "desktop-builds");
}

/** `buildKey`, or null for a tree this can't read whole, which is then built and not shared. */
function sharedKey(desktop) {
  try {
    return buildKey(desktop);
  } catch {
    return null;
  }
}

/** Every file of a build with its size, so a copy can be told from the whole. */
function filesOf(build) {
  return readdirSync(build, { recursive: true, withFileTypes: true })
    .filter((entry) => entry.isFile() && ![STAMP_NAME, FILES_NAME].includes(entry.name))
    .map((entry) => join(entry.parentPath, entry.name))
    .map((file) => `${relative(build, file)}\t${statSync(file).size}`)
    .sort()
    .join("\n");
}

// `cp` in a process of its own: Node's cpSync ends this one when a folder goes while it copies.
const copied = (from, to) => spawnSync("cp", ["-R", from, to], { stdio: "ignore" }).status === 0;

/** Puts the build `key` names in `desktop/out`; false when no checkout has shared it, or it didn't
 * come across whole (another `up` was removing it, or it lost a file), and the build that follows
 * replaces it. */
function takeShared(shared, key, desktop) {
  const kept = join(shared, key);
  const out = join(desktop, "out");
  try {
    const files = readFileSync(join(kept, FILES_NAME), "utf8");
    utimesSync(kept, new Date(), new Date());
    rmSync(out, { recursive: true, force: true });
    if (copied(kept, out) && filesOf(out) === files) return true;
    rmSync(kept, { recursive: true, force: true });
  } catch {
    // None shared, or it went meanwhile.
  }
  return false;
}

/** Keeps `desktop/out` for the other checkouts, whole or not at all, and the newest builds only.
 * Sharing is a saving, never a reason for `up` to fail. */
function share(shared, key, desktop) {
  const partial = join(shared, `.${key}.${process.pid}`);
  try {
    mkdirSync(shared, { recursive: true });
    if (!copied(join(desktop, "out"), partial)) return;
    rmSync(join(partial, STAMP_NAME), { force: true });
    writeFileSync(join(partial, FILES_NAME), filesOf(partial));
    if (existsSync(join(shared, key))) return;
    renameSync(partial, join(shared, key));
    const kept = readdirSync(shared)
      .filter((name) => !name.startsWith("."))
      .map((name) => ({ name, at: statSync(join(shared, name)).mtimeMs }))
      .sort((a, b) => b.at - a.at);
    for (const { name } of kept.slice(KEPT_BUILDS))
      rmSync(join(shared, name), { recursive: true, force: true });
  } catch {
    // The next `up` builds, as it would have.
  } finally {
    rmSync(partial, { recursive: true, force: true });
  }
}

/** Builds `desktop` unless `skip`, the last build is current or another checkout has shared a build
 * of the same files. Resolves to "built", "current", "shared" or "skipped"; rejects when the build
 * fails or can't start, its output in `log`. */
export function buildDesktop(desktop, log, skip, shared = sharedBuilds()) {
  if (skip) return Promise.resolve("skipped");
  if (desktopBuildCurrent(desktop)) return Promise.resolve("current");
  const fingerprint = readFingerprint(desktop);
  const key = shared && sharedKey(desktop);
  if (key && takeShared(shared, key, desktop)) {
    markDesktopBuilt(desktop, fingerprint);
    return Promise.resolve("shared");
  }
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
      // Not a build whose files changed under it, nor one without the brand's font.
      const whole = !readFileSync(log, "utf8").includes(FONT_MISSING);
      if (key && whole && sharedKey(desktop) === key) share(shared, key, desktop);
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
