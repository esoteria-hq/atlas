// `explore`: Bombadil (antithesishq/bombadil) clicks, types and reloads through a throwaway scripted
// run's main window at random, checking explore/atlas.ts's rules at every step, then sums its trace up.
import { execFileSync, spawnSync } from "node:child_process";
import { copyFileSync, existsSync, mkdirSync, openSync, readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import { scriptedFixture } from "./fixture-modes.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO = join(HERE, "../../..");
const DESKTOP = join(REPO, "desktop");
const BOMBADIL = join(DESKTOP, "node_modules/@antithesishq/bombadil/bin/bombadil.js");
const isMain = (url) => url.startsWith("file://") && url.endsWith("/out/renderer/index.html");

/** Why this run can't be explored, or null. Random clicks press Send and Connect, so only a run
 * whose model and suppliers are scripted, off the user's screen, is safe to hand to Bombadil. */
export function exploreRefusal(state, platform) {
  if (state.kept !== undefined)
    return `explore never drives a kept profile ("${state.kept}"): its real accounts would get the clicks`;
  if (!scriptedFixture(state.fixture))
    return "explore needs a scripted fixture (up --fixture productivity): random clicks press Send, and a live model bills each message";
  if (platform !== "linux")
    return "explore runs on Linux only (infra/verify-linux/verify explore, or CI): on a Mac its clicks open the browser and System Settings on the user's screen";
  return null;
}

const cases = ["approvals", "chats", "routines"];

export function caseRefusal(state, platform, name) {
  return exploreRefusal(state, platform) ??
    (state.fixture !== "productivity" ? "explore-case needs --fixture productivity" :
      cases.includes(name) ? null : `choose a case from ${cases.join(", ")}`);
}

export async function runCase(state, name, withMain, fail) {
  const refusal = caseRefusal(state, process.platform, name);
  if (refusal) fail(refusal);
  const { check } = await import(`../../../infra/verify-linux/explore-${name}.mjs`);
  const evidence = join(state.dir, "evidence");
  const verify = (...args) => execFileSync(process.execPath,
    [join(HERE, "atlas-verify.mjs"), "--run", state.id, ...args],
    { cwd: REPO, encoding: "utf8", env: { ...process.env, ATLAS_HOME: state.home } });
  const rpc = (method, params = {}) => JSON.parse(verify("rpc", method, JSON.stringify(params)));
  await withMain(state, async (page) => {
    try {
      await check({ page, state, verify, rpc, evidence });
    } catch (error) {
      await page.screenshot({ path: join(evidence, `${name}-failed.png`) }).catch(console.error);
      throw error;
    }
  });
  console.log(`passed: ${name}`);
}

/** Bombadil attaches to the first page DevTools lists (0.7.10 has no way to name one), and Atlas
 * also has a hidden capsule window: null when that first page is the main window. */
export function mainFirstRefusal(targetInfos) {
  const pages = targetInfos.filter((target) => target.type === "page");
  if (!pages.length) return "no window to explore: run doctor";
  if (isMain(pages[0].url)) return null;
  const first = pages[0].url.includes("#capsule") ? "the capsule" : pages[0].url;
  return `Bombadil would drive ${first}, listed before the main window; nothing was explored`;
}

/** The window Bombadil says it picked when several were open, or null when it didn't say. */
export function pickedWindow(log) {
  return /picking the first one: (\S+)/.exec(log)?.[1] ?? null;
}

const kindOf = (action) => (typeof action === "string" ? action : Object.keys(action)[0]);

/** A Bombadil trace (trace.jsonl) in short: its steps by kind, each rule it broke (how often,
 * first when, that state's screenshot) and the lowest page and memory figures of its first and
 * last minute. A minute's lowest is what was left after garbage collection, so a leak shows as a
 * last floor far above the first; one high reading is only garbage not yet collected. */
export function summarize(traceText) {
  const states = traceText.split("\n").filter(Boolean).map((line) => JSON.parse(line));
  const start = states[0].timestamp / 1e6;
  const seconds = (state) => state.timestamp / 1e6 - start;
  const actions = {};
  const visits = new Map();
  let previous;
  const broken = new Map();
  const minutes = new Map();
  for (const state of states) {
    const area = state.snapshots?.find((item) => item.name === "area")?.value;
    if (area && area !== previous) visits.set(area, (visits.get(area) ?? 0) + 1);
    previous = area;
    if (state.action) actions[kindOf(state.action)] = (actions[kindOf(state.action)] ?? 0) + 1;
    for (const { name } of state.violations ?? []) {
      const seen = broken.get(name);
      if (seen) seen.states += 1;
      else
        broken.set(name, {
          rule: name,
          states: 1,
          firstAt: Math.round(seconds(state)),
          screenshot: state.state.screenshot,
        });
    }
    const minute = Math.floor(seconds(state) / 60);
    const { dom_nodes, js_event_listeners, js_heap_used } = state.state.resources;
    const low = minutes.get(minute) ?? { minute, domNodes: Infinity, listeners: Infinity, heapMb: Infinity };
    low.domNodes = Math.min(low.domNodes, dom_nodes);
    low.listeners = Math.min(low.listeners, js_event_listeners);
    low.heapMb = Math.min(low.heapMb, Math.round(js_heap_used / 1e6));
    minutes.set(minute, low);
  }
  const lows = [...minutes.values()];
  return {
    visits: Object.fromEntries(visits),
    firstScreenshot: states[0].state.screenshot,
    states: states.length,
    minutes: Math.round(seconds(states.at(-1)) / 6) / 10,
    actions,
    broken: [...broken.values()],
    floor: { first: lows[0], last: lows.at(-1) },
  };
}

/** The Atlas rules and the engine's tool names beside them, for the rules to import. */
function stageSpecification(dir, fail) {
  const names = spawnSync(
    "uv",
    ["run", "python", "-c", "import json; from atlas.tools.registry import registered_names; print(json.dumps(sorted(registered_names())))"],
    { cwd: REPO, encoding: "utf8" },
  );
  if (names.status !== 0) fail(`couldn't list the engine's tool names:\n${names.stderr}`);
  mkdirSync(dir, { recursive: true });
  writeFileSync(join(dir, "tool-names.json"), names.stdout);
  copyFileSync(join(HERE, "explore/atlas.ts"), join(dir, "atlas.ts"));
  return join(dir, "atlas.ts");
}

async function pageTargets(cdpPort) {
  const { chromium } = createRequire(join(DESKTOP, "package.json"))("playwright-core");
  const browser = await chromium.connectOverCDP(`http://127.0.0.1:${cdpPort}`);
  try {
    const main = browser.contexts().flatMap((context) => context.pages()).find((page) => isMain(page.url()));
    await main?.bringToFront();
    const session = await browser.newBrowserCDPSession();
    const { targetInfos } = await session.send("Target.getTargets", { filter: [{ type: "page" }] });
    return targetInfos;
  } finally {
    // Leaves Atlas running: only the DevTools connection ends.
    await browser.close();
  }
}

export const DEFAULT_LEAK_LIMITS = {
  minMinutes: 3,
  heapGrowthMb: 120,
  domGrowth: 4000,
  listenerGrowth: 2000,
};

/** Sustained growth of the post-GC per-minute floor across a multi-minute run, or an empty list. */
export function leakProblems(summary, limits = DEFAULT_LEAK_LIMITS) {
  const { first, last } = summary.floor ?? {};
  if (!first || !last || last.minute - first.minute < limits.minMinutes) return [];
  const leaks = [];
  const heapDelta = last.heapMb - first.heapMb;
  if (heapDelta > limits.heapGrowthMb)
    leaks.push(`memory floor grew by ${heapDelta} MB (${first.heapMb} -> ${last.heapMb} MB, limit ${limits.heapGrowthMb} MB)`);
  const domDelta = last.domNodes - first.domNodes;
  if (domDelta > limits.domGrowth)
    leaks.push(`page element floor grew by ${domDelta} (${first.domNodes} -> ${last.domNodes}, limit ${limits.domGrowth})`);
  const listenerDelta = last.listeners - first.listeners;
  if (listenerDelta > limits.listenerGrowth)
    leaks.push(`listener floor grew by ${listenerDelta} (${first.listeners} -> ${last.listeners}, limit ${limits.listenerGrowth})`);
  return leaks;
}

// Only promote a repeat of the original rule. A different failure on replay can be unrelated.
export function regression(original, replay) {
  const rule = replay.broken[0]?.rule;
  if (!rule) return null;
  const rows = [];
  for (const line of original.trim().split("\n")) {
    const row = JSON.parse(line);
    row.snapshots = [];
    row.state.screenshot = "";
    rows.push(JSON.stringify(row));
    if (row.violations?.length)
      return row.violations[0].name === rule ? rows.join("\n") + "\n" : null;
  }
  return null;
}

export function testOptions(flags) {
  if (flags.reproduce !== undefined) {
    if (flags["time-limit"] !== undefined) throw new Error("Cannot use --reproduce and --time-limit together");
    return ["--reproduce", flags.reproduce];
  }
  const limit = flags["time-limit"] ?? "10m";
  if (!/^[1-9]\d*[smh]$/.test(limit)) throw new Error("--time-limit needs a positive duration such as 10m");
  return ["--time-limit", limit, "--exit-on-violation"];
}

export async function explore(state, flags, fail) {
  const refusal = exploreRefusal(state, process.platform);
  if (refusal) fail(refusal);
  const options = testOptions(flags);
  if (flags.reproduce && !existsSync(join(flags.reproduce, "trace.jsonl")))
    fail("Pass the directory containing trace.jsonl to --reproduce");
  const specification = stageSpecification(join(state.dir, "explore"), fail);
  const targetInfos = await pageTargets(state.cdpPort);
  const notMain = mainFirstRefusal(targetInfos);
  if (notMain) fail(notMain);
  const stamp = new Date().toISOString().replace(/[:.]/g, "-");
  const name = flags.reproduce ? "replay" : "explore";
  const trace = join(state.dir, "evidence", `${name}-${stamp}.bin`);
  const log = join(state.dir, "evidence", `${name}-${stamp}.log`);
  mkdirSync(dirname(trace), { recursive: true });
  console.log(`explore: Bombadil on the main window ${options.join(" ")}; steps in ${relative(REPO, log)}`);
  const out = openSync(log, "w");
  const ran = spawnSync(
    process.execPath,
    [BOMBADIL, "browser", "test-external", "--remote-debugger", `http://127.0.0.1:${state.cdpPort}`,
      ...options, "--output-path", trace, targetInfos[0].url, specification],
    { cwd: REPO, stdio: ["ignore", out, out] },
  );
  const said = readFileSync(log, "utf8");
  const picked = pickedWindow(said);
  if (picked && !isMain(picked)) fail(`Bombadil drove ${picked}, not the main window: discard this trace`);
  if (ran.status !== 0 && ran.status !== 2) fail(`Bombadil stopped (${ran.status}):\n${said.slice(-2000)}`);
  const summary = summarize(readFileSync(join(trace, "trace.jsonl"), "utf8"));
  if (!existsSync(summary.firstScreenshot)) fail("Bombadil produced no initial screenshot");
  const leaks = leakProblems(summary);
  report(summary, trace, leaks);
  if (flags.reproduce && summary.broken.length) {
    const original = readFileSync(join(flags.reproduce, "trace.jsonl"), "utf8");
    const candidate = regression(original, summary);
    if (candidate) {
      const dir = join(state.dir, "evidence", "regression");
      mkdirSync(dir, { recursive: true });
      writeFileSync(join(dir, "trace.jsonl"), candidate);
      console.log(`reproduced: ${summary.broken[0].rule}, regression in ${relative(REPO, dir)}`);
    } else {
      console.log("replay: different violation");
    }
  }
  return ran.status === 2 || summary.broken.length || leaks.length ? 2 : 0;
}

function report(summary, trace, leaks = []) {
  const steps = Object.entries(summary.actions).map(([kind, n]) => `${kind} ${n}`).join(", ");
  console.log(`explore: ${summary.states} states in ${summary.minutes} min (${steps})`);
  console.log(`coverage: screen visits ${JSON.stringify(summary.visits)}`);
  if (!summary.broken.length && !leaks.length) console.log("every rule held");
  for (const { rule, states, firstAt, screenshot } of summary.broken)
    console.log(`broken: ${rule} in ${states} states, first at ${firstAt} s (${relative(REPO, screenshot)})`);
  for (const leak of leaks) console.log(`leaked: ${leak}`);
  const { first, last } = summary.floor;
  console.log(
    `lowest per minute, first -> last: page elements ${first.domNodes} -> ${last.domNodes}, ` +
      `listeners ${first.listeners} -> ${last.listeners}, memory ${first.heapMb} -> ${last.heapMb} MB`,
  );
  console.log(`trace: ${relative(REPO, trace)}`);
}
