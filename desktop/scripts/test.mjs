#!/usr/bin/env node
// The desktop's tests under `bun test`, split as vitest.config.ts split them: main and renderer
// logic (.test.ts) without a DOM, renderer views (.test.tsx) in jsdom with React's compiler, and the
// main window's render counts (.renders.tsx) behind a counter of React's commits. Each file loads
// its modules afresh in a shared worker, in an order shuffled each run (its seed printed, so a run
// can be repeated), so a test that leans on another file's leftovers fails. The groups run side by
// side, the cores split between them by their share of the files' times, so a group held up by one
// long file leaves its cores to the others rather than idle. --shard=i/n is dealt here, not by
// bun test (which deals each group on its own, so one shard could get every long file of a group):
// every test file, longest first, goes to the shard with the least time so far.
//   bun run test [--shard=i/n] [--seed=<n>] [--list] [file...]
/* global console, process */
import { Buffer } from "node:buffer";
import { spawn } from "node:child_process";
import { readdirSync, readFileSync, realpathSync } from "node:fs";
import { availableParallelism, tmpdir } from "node:os";
import { join, relative, sep } from "node:path";
import { hungFiles } from "./hung-tests.mjs";

const DESKTOP = join(import.meta.dirname, "..");
const SETUP = "./tests/bun-setup.ts";
const DOM = ["--environment=jsdom", "--react-compiler"];
const GROUPS = [
  { name: "node", matches: /\.test\.ts$/, flags: ["--preload", SETUP] },
  {
    name: "dom",
    matches: /\.test\.tsx$/,
    flags: ["--preload", SETUP, "--preload", "./tests/renderer/dom-setup.ts", ...DOM],
  },
  {
    // The counter loads before React does, so it sees every commit.
    name: "renders",
    matches: /\.renders\.tsx$/,
    flags: [
      "--preload",
      SETUP,
      "--preload",
      "./tests/renders/render-counter.ts",
      "--preload",
      "./tests/renderer/dom-setup.ts",
      ...DOM,
    ],
  },
];

const args = process.argv.slice(2);
const options = args.filter((arg) => arg.startsWith("--"));
const named = args.filter((arg) => !arg.startsWith("--")).map((file) => file.split(sep).join("/"));
const seed = options.find((arg) => arg.startsWith("--seed="))?.slice(7) ?? String(Date.now() % 1e9);
// Each file's time from a whole run (tests/bun-durations.json), so a shard's files sum to an even
// share and each worker starts with the slowest.
const shard = options.find((arg) => arg.startsWith("--shard="))?.slice(8);
const passed = options.filter((arg) => !arg.startsWith("--seed=") && !arg.startsWith("--shard="));
if (!passed.some((arg) => arg.startsWith("--timings")))
  passed.push("--timings=./tests/bun-durations.json");
const WINDOWS = process.platform === "win32";
// Windows starts a program several times slower than a Mac or Linux, slower again on a busy or
// ARM runner, so a test there has 20 s, not 5.
if (WINDOWS && !passed.some((arg) => arg.startsWith("--timeout"))) passed.push("--timeout=20000");
// The temp folder by its long name: a runner's can be a short one (C:\Users\RUNNER~1), which every
// real path the tests compare with it spells long.
const env = WINDOWS
  ? { ...process.env, TEMP: realpathSync.native(tmpdir()), TMP: realpathSync.native(tmpdir()) }
  : process.env;

/** Every test file under tests/, as a path from desktop/. */
function testFiles(dir = "tests") {
  return readdirSync(join(DESKTOP, dir), { withFileTypes: true }).flatMap((entry) => {
    const path = `${dir}/${entry.name}`;
    return entry.isDirectory() ? testFiles(path) : [path];
  });
}

const files = named.length
  ? named.map((file) => relative(DESKTOP, join(DESKTOP, file)).split(sep).join("/"))
  : testFiles();
// --list: the test files a run covers, one a line, run by none; CI checks its shards together ran
// each of them once (scripts/desktop_shards_ran.py).
if (options.includes("--list")) {
  for (const group of GROUPS)
    for (const file of files.filter((f) => group.matches.test(f))) console.log(file);
  process.exit(0);
}
/** Each file's time in the timings file, a file it lacks counted as the middling one. */
function timesFrom(option) {
  const recorded = JSON.parse(readFileSync(join(DESKTOP, option.split("=")[1]), "utf8")).files;
  const known = Object.values(recorded).sort((a, b) => a - b);
  const middling = known[Math.floor(known.length / 2)] ?? 1;
  return (file) => recorded[file] ?? middling;
}

/** One group's files under bun test with `workers` workers; its output, held until it ends so the
 * groups' lines don't interleave. Resolves whether every test passed, and the output. */
function run(group, mine, workers, again = false) {
  // TEST_JUNIT_DIR: each group's results as JUnit XML there, for comparing runs. A file run again
  // writes none, so each file's results are its first run's.
  const junit =
    process.env.TEST_JUNIT_DIR && !again
      ? [
          "--reporter=junit",
          `--reporter-outfile=${join(process.env.TEST_JUNIT_DIR, `${group.name}.xml`)}`,
        ]
      : [];
  const child = spawn(
    "bun",
    [
      "test",
      ...group.flags,
      // Each file loading its modules afresh in its worker.
      `--parallel=${workers}`,
      "--isolate=modules",
      "--randomize",
      `--seed=${seed}`,
      ...junit,
      ...passed,
      ...mine.map((file) => `./${file}`),
    ],
    { cwd: DESKTOP, env, stdio: ["ignore", "pipe", "pipe"] },
  );
  const said = [];
  child.stdout.on("data", (chunk) => said.push(chunk));
  child.stderr.on("data", (chunk) => said.push(chunk));
  return new Promise((done) => {
    child.on("close", (code) => {
      const output = Buffer.concat(said);
      console.log(`== ${group.name}${again ? ", again" : ""}: ${workers} of the ${CORES} cores`);
      process.stdout.write(output);
      done({ passed: code === 0, output: output.toString() });
    });
  });
}

/** The test files of shard `i` of `n`: every test file, longest first (then by name, so every
 * runner deals the same), to the shard with the least time so far. */
function dealt(tests, i, n) {
  const shards = Array.from({ length: n }, () => ({ time: 0, files: [] }));
  const longestFirst = [...tests].sort((a, b) => timeOf(b) - timeOf(a) || a.localeCompare(b));
  for (const file of longestFirst) {
    const least = shards.reduce((low, each) => (each.time < low.time ? each : low));
    least.time += timeOf(file);
    least.files.push(file);
  }
  return new Set(shards[i - 1].files);
}

const LOCAL_MAX_WORKERS = 8;

function workerCount() {
  const available = availableParallelism();
  const raw = process.env.ATLAS_TEST_WORKERS?.trim() ?? "";
  if (/^\d+$/.test(raw) && Number(raw) > 0) return Math.min(Number(raw), available);
  if (process.env.CI || process.env.GITHUB_ACTIONS) return available;
  return Math.min(available, LOCAL_MAX_WORKERS);
}

console.log(`bun test: seed ${seed} (repeat with --seed=${seed})`);
const CORES = workerCount();
const timeOf = timesFrom(passed.find((arg) => arg.startsWith("--timings")));
const tests = files.filter((file) => GROUPS.some((group) => group.matches.test(file)));
const [i, n] = (shard ?? "1/1").split("/").map(Number);
const ours = dealt(tests, i, n);
const groups = GROUPS.map((group) => ({
  group,
  mine: tests.filter((file) => ours.has(file) && group.matches.test(file)),
}));
const busy = groups.filter(({ mine }) => mine.length);
const timeIn = (mine) => mine.reduce((sum, file) => sum + timeOf(file), 0);
const total = busy.reduce((sum, { mine }) => sum + timeIn(mine), 0) || 1;
/** Whether a group whose only failures ran out their time on a Mac passes when those files run
 * once more (scripts/hung-tests.mjs); a run that failed any other way stays failed. */
async function passedAgain(group, workers, { passed, output }) {
  if (passed) return true;
  const hung = process.platform === "darwin" ? hungFiles(output) : null;
  if (!hung) return false;
  const files = hung.join(", ");
  console.log(
    `::warning title=Tests run again::${files} ran out their time; running them once more`,
  );
  return (await run(group, hung, Math.min(workers, hung.length), true)).passed;
}

const hasNode = busy.some(({ group }) => group.name === "node");
const passes = await Promise.all(
  busy.map(async ({ group, mine }) => {
    // On Windows, keep node to one worker and give dom the rest so shell tests never starve.
    const workers = WINDOWS
      ? group.name === "dom"
        ? Math.max(1, CORES - (hasNode ? 1 : 0))
        : 1
      : Math.max(1, Math.ceil((CORES * timeIn(mine)) / total));
    return passedAgain(group, workers, await run(group, mine, workers));
  }),
);
// An exit code, not process.exit: on macOS a pipe takes writes asynchronously, and exiting at once
// cut the held output short, the failures and the summary with it.
process.exitCode = passes.every(Boolean) ? 0 : 1;
