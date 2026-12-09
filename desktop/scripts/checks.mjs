#!/usr/bin/env node
// The desktop's checks, all at once: each runs to its end whatever the others do, its output shown
// as it ends, and the run fails naming every check that failed, so a change learns all its
// failures in one go.
//   node scripts/checks.mjs [--skip=<name>,...]   types, lint config, lint, format, the Markdown,
//                                                 token and brand checks and the release notes
//                                                 (`bun run lint` skips types)
//   node scripts/checks.mjs builds                the browser preview's and the website's builds
/* global console, process */
import { Buffer } from "node:buffer";
import { spawn } from "node:child_process";
import { readFileSync } from "node:fs";
import { availableParallelism } from "node:os";
import { join } from "node:path";

const DESKTOP = join(import.meta.dirname, "..");
// Each check's ceiling in seconds of CPU, as `desktop <name>` (.github/ci-budgets.json): on CI a check
// over its own fails, though it passed (scripts/ci_budgets.py does the same for the engine's).
const BUDGETS = JSON.parse(
  readFileSync(join(DESKTOP, "..", ".github", "ci-budgets.json"), "utf8"),
).checks;
const budgetOf = (name) => {
  const found = BUDGETS[`desktop ${name}`];
  return typeof found === "object" ? found.budget : found;
};
const CHECKS = {
  types: ["bun", "run", "--silent", "typecheck"],
  "lint config": ["node", "lint/config.mjs", "--check"],
  lint: ["bun", "lint", "--no-script", "--report-unused-disable-directives-severity=error"],
  format: ["bun", "fmt", "--check"],
  markdown: ["node", "scripts/check-markdown.mjs"],
  tokens: ["node", "scripts/check-tokens.mjs"],
  brand: ["node", "scripts/check-brand.mjs"],
  // A bumped desktop version has notes the app can show (scripts/check-release-notes.ts).
  "release notes": ["bun", "scripts/check-release-notes.ts"],
  // The page copy's shapes are what the kept reads return now (scripts/copy-shapes.ts).
  "copy shapes": ["bun", "scripts/copy-shapes.ts", "--check"],
  // Every file under src/ is imported (scripts/check-unused.ts).
  unused: ["bun", "scripts/check-unused.ts"],
  // Root scripts/*.mjs and cloud_computer/run_code/worker.mjs lint clean.
  "extra js": ["python3", "../scripts/check_extra_scripts.py", "--bun-lint-only"],
};
// Each build is mostly one core compiling every renderer file through React's compiler, so the two
// side by side take about as long as one.
const BUILDS = {
  "preview build": ["bun", "run", "--silent", "preview:build"],
  "web build": ["bun", "run", "--silent", "web:build"],
};

const args = process.argv.slice(2);
const skipped = (args.find((arg) => arg.startsWith("--skip="))?.slice(7) ?? "").split(",");
const isBuilds = args.includes("builds");
const chosen = isBuilds ? BUILDS : CHECKS;
const runs = Object.entries(chosen).filter(([name]) => !skipped.includes(name));
// Divide React Compiler worker threads evenly across parallel Vite builds so all cores stay busy
// without oversubscribing.
const buildEnv = isBuilds
  ? {
      ...process.env,
      ATLAS_REACT_COMPILER_WORKERS: String(
        Math.max(1, Math.ceil(availableParallelism() / Math.max(1, runs.length))),
      ),
    }
  : process.env;

// Runs a check through bash, whose `times` then writes to fd 3 the CPU time (user, system) of
// what it waited for: the check and every process it started. Node gives no child's CPU time.
const COSTED = ['"$@"; code=$?; times >&3; exit $code', "check"];

/** The CPU seconds bash's `times` reported for its children (its second line: `0m1.20s 0m0.31s`). */
function cpuOf(times) {
  const children = times.trim().split("\n").at(-1) ?? "";
  return [...children.matchAll(/(\d+)m([\d.]+)s/g)].reduce(
    (sum, [, minutes, seconds]) => sum + Number(minutes) * 60 + Number(seconds),
    0,
  );
}

/** One check run to its end; its output, held until then so the checks' lines don't interleave.
 * Resolves whether it passed. On CI a check fails when its CPU time is over its budget: a slow
 * runner, or the checks running beside it, make a check wait longer without making it cost more
 * (.github/ci-budgets.json). */
function run(name, command) {
  const started = Date.now();
  const costed = process.platform !== "win32";
  const [program, ...rest] = costed ? ["bash", "-c", ...COSTED, ...command] : command;
  const child = spawn(program, rest, {
    cwd: DESKTOP,
    env: buildEnv,
    stdio: ["ignore", "pipe", "pipe", ...(costed ? ["pipe"] : [])],
  });
  const said = [];
  const times = [];
  child.stdout.on("data", (chunk) => said.push(chunk));
  child.stderr.on("data", (chunk) => said.push(chunk));
  child.stdio[3]?.on("data", (chunk) => times.push(chunk));
  return new Promise((done) => {
    child.on("close", (code) => {
      const secs = (Date.now() - started) / 1000;
      const cpu = costed ? cpuOf(Buffer.concat(times).toString()) : undefined;
      const budget = budgetOf(name);
      const slow =
        process.env.CI === "true" && budget !== undefined && cpu !== undefined && cpu > budget;
      const verdict = code !== 0 ? "FAILED" : slow ? "FAILED, over its budget" : "passed";
      const cost = cpu === undefined ? "" : `, ${cpu.toFixed(1)} s of CPU`;
      const of = budget === undefined ? "" : ` of its ${budget} s budget`;
      console.log(`== ${name}: ${verdict} in ${secs.toFixed(1)} s${cost}${of}`);
      process.stdout.write(Buffer.concat(said));
      done(code === 0 && !slow);
    });
  });
}

const passes = await Promise.all(runs.map(([name, command]) => run(name, command)));
const failed = runs.filter((_, index) => !passes[index]).map(([name]) => name);
if (failed.length) {
  console.log(`checks: failed: ${failed.join(", ")}`);
  process.exit(1);
}
