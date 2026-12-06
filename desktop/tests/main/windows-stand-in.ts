// A program a test stands in for on Windows, which runs a program only as an .exe, never a shell
// script: Bun's compiled runner, linked under the program's name, runs the script of the same name
// beside it (`claude.exe` runs `claude.mjs`). Windows scans a new program the first time it starts,
// 10 s for this one on the dev VM, so the runner is built once in the temp folder for every run
// and test file, started once there, and linked, never copied.
import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, linkSync, renameSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const RUNNER = `import { pathToFileURL } from "node:url";
await import(pathToFileURL(process.execPath.replace(/\\.exe$/i, ".mjs")).href);
`;

/** The runner's build for this Bun and this runner. */
const BUILT = join(
  tmpdir(),
  `atlas-stand-in-${process.versions["bun"] ?? "none"}-${createHash("sha256").update(RUNNER).digest("hex").slice(0, 12)}.exe`,
);

let ready = false;

/** Builds the runner unless a run before did, and starts it once. A test file calls it before its
 * tests, with time for Windows's scan: `beforeAll(standInsReady, 120_000)`. */
export function standInsReady(): void {
  if (process.platform !== "win32" || ready) return;
  if (!existsSync(BUILT)) build();
  spawnSync(BUILT, { timeout: 110_000 });
  ready = true;
}

function build(): void {
  if (!process.versions["bun"])
    throw new Error("A Windows stand-in is built with Bun: run the tests with `bun run test`.");
  const source = `${BUILT}.${process.pid}.ts`;
  const mine = `${BUILT}.${process.pid}.exe`;
  writeFileSync(source, RUNNER);
  const built = spawnSync(process.execPath, ["build", "--compile", source, "--outfile", mine], {
    encoding: "utf8",
  });
  rmSync(source, { force: true });
  if (built.status !== 0) throw new Error(`bun build --compile failed: ${built.stderr}`);
  try {
    renameSync(mine, BUILT);
  } catch {
    // Another test file built it meanwhile.
    rmSync(mine, { force: true });
  }
}

/** Puts a program at `exe` (an .exe path in the temp folder) that runs `script`, an ES module that
 * reads its arguments from `process.argv.slice(2)`. */
export function standIn(exe: string, script: string): void {
  standInsReady();
  linkSync(BUILT, exe);
  writeFileSync(exe.replace(/\.exe$/i, ".mjs"), script);
}
