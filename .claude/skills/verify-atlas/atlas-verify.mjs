#!/usr/bin/env node
// A throwaway real engine and built desktop, driven through visible controls and JSON-RPC.
// Run `atlas-verify.mjs help` for the commands.
import { spawn, spawnSync } from "node:child_process";
import { randomUUID } from "node:crypto";
import { createRequire } from "node:module";
import {
  existsSync,
  mkdirSync,
  openSync,
  readFileSync,
  readdirSync,
  rmSync,
  statSync,
  writeFileSync,
} from "node:fs";
import { createServer } from "node:net";
import { homedir } from "node:os";
import { dirname, join, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";
import { HELP } from "./help.mjs";
import { screenInput } from "./screen-input.mjs";
import { FIXTURES, fixtureLabel, profileVaultKey, runEnvironment } from "./fixture-modes.mjs";
import { actionTarget, clickTarget, disclose, sayToWindow, setField, undoAfter } from "./actions.mjs";
import { fault } from "./faults.mjs";
import { engineCall } from "./engine-rpc.mjs";
import { alive, relaunched, stopGroup } from "./processes.mjs";
import { filesSetting, standInRefusal } from "./stand-in-home.mjs";
import { buildDesktop, failedStarts, freePort, runFolders, setUpStep } from "./start-up.mjs";
import { startWebsite } from "./website.mjs";
import { VERIFY_HELPER_ENV, writeKeyHelper } from "./key-helper.mjs";
import { seed } from "./seed.mjs";
import { explore } from "./explore-run.mjs";
import { fixtureCommand } from "./fixture-command.mjs";
import { capsuleCommand } from "./capsule-command.mjs";
import { openAppPage } from "./app-page.mjs";
import { engineArgs, restart, restartEnvironment } from "./restart.mjs";
import { menuCommand } from "./menu-command.mjs";
import { recordCommand, stopRecording } from "./record.mjs";
import { publish } from "./publish.mjs";
import { upInstalled } from "./installed.mjs";
import { doctorBeforeInstall, firstLaunchEngine, uninstallFirstLaunch, upFirstLaunch } from "./first-launch.mjs";

const REPO = resolve(dirname(fileURLToPath(import.meta.url)), "../../..");
const RUNS = join(REPO, ".verify");
const DESKTOP = join(REPO, "desktop");
const TOKEN = "dev";
// A kept profile (`up --keep <name>`) outlives its runs, so the real accounts signed into it once
// stay signed in. Its engine is on the port Google and Microsoft have as a development return
// address (`http://127.0.0.1:8700/oauth/callback`), `atlas serve`'s own default.
const KEPT = join(RUNS, "kept");
const KEPT_PORT = 8700;
// What `rpc` and the health check present: the engine's token, or in a website run a desktop
// Device's key at the gateway.
let key = TOKEN;
const { values: flags, positionals } = parseArgs({
  allowPositionals: true,
  options: {
    run: { type: "string" },
    viewport: { type: "string" },
    exact: { type: "boolean", default: false },
    label: { type: "boolean", default: false },
    in: { type: "string" },
    nth: { type: "string" },
    undo: { type: "string" },
    "over-app": { type: "string" },
    gone: { type: "boolean", default: false },
    right: { type: "boolean", default: false },
    enabled: { type: "boolean", default: false },
    timeout: { type: "string", default: "15000" },
    "no-build": { type: "boolean", default: false },
    onboarding: { type: "boolean", default: false },
    fixture: { type: "string" },
    website: { type: "boolean", default: false },
    plan: { type: "string", default: "free" },
    "cloud-binding": { type: "string" },
    keep: { type: "string" },
    installed: { type: "string" },
    app: { type: "string" },
    "first-launch": { type: "boolean", default: false },
    files: { type: "string" },
    "as-rep": { type: "boolean", default: false },
    "real-helper": { type: "boolean", default: false },
    "public-screen": { type: "boolean", default: false },
    forget: { type: "boolean", default: false },
    "time-limit": { type: "string" },
    upload: { type: "boolean", default: false },
  },
});
const [command = "help", ...args] = positionals;
// A packaged app (`--app`, e.g. a Linux AppImage) is driven as built: nothing to build.
if (flags.app !== undefined) flags["no-build"] = true;

/** The note `up` and `doctor` print when this Mac lacks what the engine draws an Office file's
 * pages with (its preview, and Atlas's own look at what it made); null when it has both. */
function pageToolsNote() {
  const missing = [];
  if (spawnSync("which", ["soffice"]).status !== 0)
    missing.push("LibreOffice (brew install --cask libreoffice)");
  if (spawnSync("which", ["pdftoppm"]).status !== 0)
    missing.push("poppler (brew install poppler)");
  return missing.length
    ? `note ${missing.join(" and ")} missing: decks and documents preview as words, and Atlas can't look at their pages`
    : null;
}

const fail = (message) => {
  console.error(`atlas-verify: ${message}`);
  process.exit(1);
};

// --- the run's state ------------------------------------------------------------------------

function runDir() {
  const id =
    flags.run ??
    (existsSync(join(RUNS, "latest"))
      ? readFileSync(join(RUNS, "latest"), "utf8").trim()
      : "");
  if (!id || !existsSync(join(RUNS, id, "state.json")))
    fail("no run; start one with `up`");
  return join(RUNS, id);
}

const readState = (dir = runDir()) => {
  const state = {
    dir,
    ...JSON.parse(readFileSync(join(dir, "state.json"), "utf8")),
  };
  if (state.website) websiteAt = state.website;
  if (state.website || state.installed) key = state.key;
  // A first launch's engine is the one its installer set up, once it has.
  const firstEngine = state.firstLaunch ? firstLaunchEngine(state) : null;
  if (firstEngine) {
    key = firstEngine.token;
    state.enginePort = firstEngine.port;
  }
  return state;
};
const writeState = (dir, state) =>
  writeFileSync(join(dir, "state.json"), JSON.stringify(state, null, 2));

async function waitFor(what, check, ms) {
  const until = Date.now() + ms;
  for (;;) {
    try {
      if (await check()) return;
    } catch {
      // Not up yet.
    }
    if (Date.now() > until) fail(`${what} not ready after ${ms / 1000}s`);
    await new Promise((r) => setTimeout(r, 500));
  }
}

// --- processes ------------------------------------------------------------------------------

function step(what, cmd, cmdArgs, env, log, input) {
  const said = setUpStep(cmd, cmdArgs, { cwd: REPO, env, log, input });
  if (said !== null)
    fail(`${what} failed${said ? `: ${said}` : ""}; see ${relative(REPO, log)}`);
}

/** Started in a process group of its own, so `down` stops it and everything it started. */
function background(cmd, cmdArgs, env, log) {
  const out = openSync(log, "a");
  const child = spawn(cmd, cmdArgs, {
    cwd: REPO,
    env,
    detached: true,
    stdio: ["ignore", out, out],
  });
  child.unref();
  return child.pid;
}

// A starting process is waited on while it lives, up to this long: a loaded Mac's container took
// 2.5 minutes to start one (2026-11-09).
const START_LIMIT_MS = 300_000;

/** Waits until `ready`, failing at once if `pid` stops first. */
const whileAlive = (what, pid, log, ready) =>
  waitFor(
    what,
    async () => {
      if (!alive(pid)) fail(`${what} stopped before it was ready; see ${relative(REPO, log)}`);
      return ready();
    },
    START_LIMIT_MS,
  );

// --- the engine -----------------------------------------------------------------------------

const health = async (port) =>
  (
    await fetch(`http://127.0.0.1:${port}/health`, {
      headers: { Authorization: `Bearer ${key}` },
    })
  ).status;

/** One JSON-RPC call on the run's engine at `port` (engine-rpc.mjs). */
const rpc = (port, method, params, timeoutMs) =>
  engineCall({ port, key, method, params, timeoutMs });

/** The main window: the built renderer's page without a hash (the capsule's is #capsule); in a
 * website run, the website's page (anything at its address but the fake Google's). */
let websiteAt = null;
const isMain = (url) =>
  websiteAt
    ? url.startsWith(websiteAt) && !url.startsWith(`${websiteAt}/fake-google`)
    : url.startsWith("file://") && url.endsWith("/out/renderer/index.html");

async function targets(cdpPort) {
  return (
    await (await fetch(`http://127.0.0.1:${cdpPort}/json/list`)).json()
  ).filter((t) => t.type === "page");
}

async function withMain(state, act) {
  const { chromium } = createRequire(join(DESKTOP, "package.json"))(
    "playwright-core",
  );
  const { browser, page } = await openAppPage({
    connect: () => chromium.connectOverCDP(`http://127.0.0.1:${state.cdpPort}`),
    find: (connected) =>
      connected
        .contexts()
        .flatMap((context) => context.pages())
        .find((p) => isMain(p.url())),
    missing: "the main window isn't open; run doctor",
    timeoutMs: Number(flags.timeout),
  }).catch((error) => fail(error.message));
  try {
    if (flags.viewport) {
      const [width, height] = flags.viewport.split("x").map(Number);
      if (!(width >= 600 && height >= 500)) fail("viewport needs width>=600 height>=500");
      await page.setViewportSize({ width, height });
    }
    return await act(page);
  } finally {
    // Leaves Atlas running: only the DevTools connection ends.
    await browser.close();
  }
}

const target = (page, role, name) =>
  actionTarget(page, role, name, flags, fail);

function evidencePath(state, path, extension) {
  if (!path) fail("name the evidence, e.g. chat/reply");
  const file = join(state.dir, "evidence", `${path}${extension}`);
  mkdirSync(dirname(file), { recursive: true });
  return file;
}

/** Port 8700 is free, or why a kept run can't start. */
async function keptPortFree() {
  try {
    await new Promise((done, failed) => {
      const server = createServer();
      server.once("error", failed);
      server.listen(KEPT_PORT, "127.0.0.1", () => server.close(done));
    });
  } catch {
    fail(
      `port ${KEPT_PORT} is taken (another kept run, or an \`atlas serve\`): stop it first, since ` +
        "the accounts' sign-ins come back only there",
    );
  }
}

async function up() {
  if (flags["cloud-binding"] && (flags.fixture || flags.website))
    fail("choose a live cloud binding or a scripted/website fixture");
  if (flags["as-rep"] && flags.website)
    fail("--as-rep is for the desktop app: a website run drives Chrome, which has no developer mode");
  if (flags.keep !== undefined) {
    if (flags.fixture || flags.website || flags["cloud-binding"])
      fail("--keep is for real accounts: run it without a fixture, --website or --cloud-binding");
    if (!/^[a-z0-9][a-z0-9-]{0,40}$/.test(flags.keep))
      fail("--keep takes a short name: lowercase letters, digits and dashes");
    await keptPortFree();
  }
  const began = Date.now();
  const id = `${new Date().toISOString().slice(0, 19).replace(/[:T]/g, "-")}-${process.pid}`;
  const dir = join(RUNS, id);
  if (flags.installed !== undefined) {
    if (flags.fixture || flags.website || flags.keep !== undefined || flags["cloud-binding"])
      fail("--installed drives the installer's own engine: no fixture, --website, --keep or binding");
    runFolders(dir, process.env.ATLAS_VERIFY_SHARED);
    const building = buildDesktop(DESKTOP, join(dir, "logs", "build.log"), flags["no-build"]).catch(() => fail("the desktop build failed"));
    const run = { fail, health, writeState, startDesktop, building, latest: join(RUNS, "latest") };
    return upInstalled({ folder: flags.installed, id, dir, developerOff: flags["as-rep"], run: { ...run, useKey: (k) => (key = k) } }); // allow-word: rep - the flag's name
  }
  if (flags["first-launch"]) {
    const build = () => buildDesktop(DESKTOP, join(dir, "logs", "build.log"), flags["no-build"]);
    const run = { fail, runFolders, build, writeState, startDesktop, latest: join(RUNS, "latest") };
    return upFirstLaunch({ id, dir, flags, run });
  }
  const home = flags.keep !== undefined ? join(KEPT, flags.keep, "home") : join(dir, "home");
  const reused = flags.keep !== undefined && existsSync(join(home, "client.json"));
  const logs = join(dir, "logs");
  const { env, modelKey } = runEnvironment({
    repo: REPO,
    home,
    fixture: flags.fixture,
    accounts: flags.keep !== undefined,
  });
  delete env.ELECTRON_RENDERER_URL;
  // The app as a rep's packaged install shows it: developer mode (the team's Task details and
  // costs) off, as `desktop/src/main/developer.ts` reads ATLAS_DEVELOPER=0.
  if (flags["as-rep"]) env.ATLAS_DEVELOPER = "0";
  // Files on, over a stand-in home folder: the desktop finds Desktop, Documents and Downloads
  // under HOME (`desktop/src/main/device/index.ts`), so the LLM wiki reads only that folder's,
  // never the rep's own. Only the desktop gets it (`startDesktop`): the engine, its worker and uv
  // keep the real home.
  const files = flags.files === undefined ? undefined : resolve(flags.files);
  if (files !== undefined) {
    if (!existsSync(files) || !statSync(files).isDirectory())
      fail(`--files needs a folder that exists: ${files}`);
    const refused = standInRefusal(files, homedir());
    if (refused) fail(refused);
  }
  if (flags.fixture && !Object.hasOwn(FIXTURES, flags.fixture))
    fail(
      `unknown isolated fixture; choose ${Object.keys(FIXTURES).join(" or ")}`,
    );
  mkdirSync(home, { recursive: true });
  // The engine reads files itself where no Mac app does (a Linux engine): only the stand-in's, or
  // none, never this computer's own.
  const config = join(home, "config.yaml");
  writeFileSync(config, filesSetting(existsSync(config) ? readFileSync(config, "utf8") : "", files));
  runFolders(dir, process.env.ATLAS_VERIFY_SHARED);
  // The Vault opens only under ATLAS_VAULT_KEY from the key file (`atlas/store/vault.py`). Each
  // profile gets its own, kept in the profile so a kept one's Vault opens again on reuse and a
  // throwaway one's goes with `down`; never the server's or the developer's.
  env.ATLAS_VAULT_KEY = profileVaultKey(home);
  writeFileSync(join(RUNS, "latest"), id);
  const state = {
    id,
    home,
    // The configured model's key (config/models.yaml): OpenAI's, Kimi's or DeepSeek's.
    openai: Boolean(env[modelKey]),
    modelKey,
    fixture: flags.fixture,
    kept: flags.keep,
    files,
    realHelper: flags["real-helper"],
  };
  writeState(dir, state);

  const setToken = () =>
    step("atlas token set", "uv", ["run", "atlas", "token", "set"], env, join(logs, "setup.log"), `${TOKEN}\n`);
  if (flags.website) {
    // The engine migrates the profile as it opens it (`atlas/store/db.py`); the website's gateway
    // reads it first.
    step("atlas migrate", "uv", ["run", "atlas", "migrate"], env, join(logs, "setup.log"));
    setToken();
    await startWebsite(state, dir, env, {
      step,
      background,
      freePort,
      waitFor,
      health,
      targets,
      isMain,
      writeState,
      fail,
      build: !flags["no-build"],
      plan: flags.plan,
      useWebsite: (address, presented) => {
        websiteAt = address;
        if (presented) key = presented;
      },
    });
    console.log(
      `run ${id}: website ${state.website} (gateway, engine on ${state.socket}), Chrome DevTools ${state.cdpPort}`,
    );
    console.log(
      `profile ${relative(REPO, home)}, evidence ${relative(REPO, join(dir, "evidence"))}`,
    );
    return;
  }
  // Built while the engine starts.
  const building = buildDesktop(DESKTOP, join(logs, "build.log"), flags["no-build"]).catch(() =>
    fail(`the desktop build failed; see ${relative(REPO, join(logs, "build.log"))}`),
  );
  // Checked again just before the engine takes it: two kept runs started together both passed
  // the first check.
  if (flags.keep !== undefined) await keptPortFree();
  state.enginePort = flags.keep !== undefined ? KEPT_PORT : await freePort();
  if (flags["cloud-binding"]) state.binding = resolve(flags["cloud-binding"]);
  state.enginePid = background(
    "uv",
    engineArgs({ ...state, port: state.enginePort, fixtures: FIXTURES }),
    env,
    join(logs, "engine.log"),
  );
  writeState(dir, state);
  setToken();
  await whileAlive(
    "the engine",
    state.enginePid,
    join(logs, "engine.log"),
    async () => (await health(state.enginePort)) === 200,
  );

  // A kept run is a user's whole Atlas, so it also runs the profile's worker, as the server does
  // (`atlas-worker@.service`). Reading the accounts into the Rolodex is the engine's own work
  // (`atlas serve`), in every run.
  if (state.kept !== undefined) {
    state.workerPid = background("uv", ["run", "atlas", "worker"], env, join(logs, "worker.log"));
    writeState(dir, state);
  }
  const built = await building;
  await startDesktop(state, dir, env, reused);

  console.log(
    `run ${id}: engine 127.0.0.1:${state.enginePort}, desktop DevTools ${state.cdpPort} (ready in ${Math.round((Date.now() - began) / 1000)} s)`,
  );
  if (built === "current")
    console.log("desktop build skipped: nothing under desktop/ changed since the last one");
  console.log(
    `profile ${relative(REPO, home)}, evidence ${relative(REPO, join(dir, "evidence"))}`,
  );
  if (state.kept !== undefined)
    console.log(
      `kept profile "${state.kept}" (${reused ? "reused: its sign-ins stay" : "new: sign each account in once"}); \`down\` keeps it, \`down --forget\` deletes it`,
    );
  if (state.files)
    console.log(`Files on: the LLM wiki reads only ${state.files} (Desktop, Documents, Downloads)`);
  if (state.fixture) console.log(fixtureLabel(state.fixture));
  if (!state.openai && !state.fixture)
    console.log(
      `${modelKey} (the configured model's key) isn't set: chat, routines and approvals will fail`,
    );
  const pages = pageToolsNote();
  if (pages) console.log(pages);
}

async function startDesktop(state, dir, env, reused = false) {
  const home = state.home;
  const logs = join(dir, "logs");
  // A first launch finds no client.json: the installer writes it.
  if (!state.installed && !state.firstLaunch)
    writeFileSync(
      join(home, "client.json"),
      JSON.stringify({ server_url: `http://127.0.0.1:${state.enginePort}`, token: TOKEN }),
    );
  // A reused kept profile keeps its onboarding, its device and what the rep switched on.
  if (!reused || flags.onboarding)
    writeFileSync(
      join(home, "desktop-state.json"),
      JSON.stringify({ onboarded: !flags.onboarding && !state.firstLaunch, grants_seen: [] }),
    );
  // Files off unless `--files` gave a stand-in home folder: a test profile never reads this Mac's
  // own documents or windows (Glances stays off). A reused profile keeps its device and apps.
  const devicePath = join(home, "device.json");
  const device =
    reused && existsSync(devicePath)
      ? JSON.parse(readFileSync(devicePath, "utf8"))
      : { device_id: randomUUID(), connectors: [], folders_off: ["icloud_drive"] };
  const others = (device.connectors ?? []).filter((connector) => connector !== "mac_files");
  device.connectors = state.files ? [...others, "mac_files"] : others;
  writeFileSync(devicePath, JSON.stringify({ ...device, glances_defaulted: true }));
  // A packaged app (`--app`) runs as a user runs it: its own start-up decides Chromium's sandbox,
  // and it ignores --atlas-verify, so `say` and the stand-in helper aren't there.
  const packaged = flags.app === undefined ? null : resolve(flags.app);
  if (packaged === null && !existsSync(join(DESKTOP, "out", "main", "index.js")))
    fail("no desktop build in desktop/out; run up without --no-build");

  state.cdpPort = await freePort();
  // The main process's inspector, which `fault` uses to make the app's own calls fail.
  state.inspectPort = await freePort();
  const electron = join(DESKTOP, "node_modules", ".bin", "electron");
  // --atlas-verify gives the window `say` (desktop/src/main/verify-run.ts); no rep's Atlas has it.
  // On Linux the run is a throwaway container (infra/verify-linux/), where Chromium's sandbox can't
  // start (root, no user namespaces): the app runs without it there, and only there.
  const linux = process.platform === "linux" && packaged === null ? ["--no-sandbox"] : [];
  // The voice keys work on a verify run (key-helper.mjs's stand-in), so the window's key-trouble
  // line (P45) is not on every frame; `--real-helper` runs the built helper, or none.
  const desktopEnv = state.files ? { ...env, HOME: state.files } : { ...env };
  if (!state.realHelper) desktopEnv[VERIFY_HELPER_ENV] = writeKeyHelper(dir);
  state.desktopPid = background(
    packaged ?? electron,
    [
      `--remote-debugging-port=${state.cdpPort}`,
      `--inspect=127.0.0.1:${state.inspectPort}`,
      "--atlas-verify",
      ...linux,
      ...(packaged === null ? [DESKTOP] : []),
    ],
    desktopEnv,
    join(logs, "desktop.log"),
  );
  writeState(dir, state);
  await whileAlive("the main window", state.desktopPid, join(logs, "desktop.log"), async () =>
    (await targets(state.cdpPort)).some((t) => isMain(t.url)),
  );
}

async function doctor() {
  const state = readState();
  const checks = [];
  const check = async (what, test) => {
    let ok = false;
    try {
      ok = Boolean(await test());
    } catch {
      ok = false;
    }
    checks.push([ok, what]);
  };
  if (!state.installed && !state.firstLaunch)
    await check(`engine process ${state.enginePid} running`, () => alive(state.enginePid));
  if (state.firstLaunch && state.enginePort === undefined)
    return doctorBeforeInstall(await targets(state.cdpPort).then((t) => t.some((each) => isMain(each.url)), () => false));
  if (state.workerPid)
    await check(`worker process ${state.workerPid} running`, () =>
      alive(state.workerPid),
    );
  if (state.website) {
    await check(`gateway process ${state.gatewayPid} running`, () =>
      alive(state.gatewayPid),
    );
    await check(
      `the gateway serves the profile or its plan gate at ${state.website}`,
      async () => [200, 402].includes(await health(state.enginePort)),
    );
    await check(`Chrome ${state.desktopPid} running`, () =>
      alive(state.desktopPid),
    );
    await check("the website open in Chrome", async () =>
      (await targets(state.cdpPort)).some((t) => isMain(t.url)),
    );
    for (const [ok, what] of checks)
      console.log(`${ok ? "ok  " : "FAIL"} ${what}`);
    if (checks.some(([ok]) => !ok)) process.exit(1);
    return;
  }
  await check(
    `engine on 127.0.0.1:${state.enginePort} accepts ${state.installed ? "client.json's token" : `token "${TOKEN}"`}`,
    async () => (await health(state.enginePort)) === 200,
  );
  await check(`desktop process ${state.desktopPid} running`, () =>
    alive(state.desktopPid),
  );
  await check(
    "main window open from the built app (not bun run dev)",
    async () => (await targets(state.cdpPort)).some((t) => isMain(t.url)),
  );
  await check("this desktop is the engine's connected device", async () => {
    const rep = await rpc(state.enginePort, "rep.get", {});
    return rep.devices.length > 0;
  });
  const failed = failedStarts(join(state.dir, "logs", "desktop.log"));
  checks.push([failed.length === 0, "the app started (no \"Atlas couldn't start\" in desktop.log)"]);
  for (const [ok, what] of checks)
    console.log(`${ok ? "ok  " : "FAIL"} ${what}`);
  for (const said of failed)
    console.log(`     the app said it couldn't start: ${said.replaceAll("\n", "\n     ")}`);
  if (state.fixture) console.log(fixtureLabel(state.fixture));
  if (!state.openai && !state.fixture && !state.installed)
    console.log(
      `note ${state.modelKey ?? "the configured model's key"} wasn't set at up: chat, routines and approvals can't run`,
    );
  const pages = pageToolsNote();
  if (pages) console.log(pages);
  if (checks.some(([ok]) => !ok)) process.exit(1);
}

async function down() {
  const state = readState();
  // A recording still running is finished first, while the window it records is still up.
  if (state.recording)
    console.log(await stopRecording(state, recordTools).then((l) => l.join("\n"), (e) => `note ${e.message}`));
  await stopGroup(state.desktopPid);
  for (const pid of relaunched(state)) await stopGroup(pid);
  await stopGroup(state.gatewayPid);
  await stopGroup(state.workerPid);
  await stopGroup(state.enginePid);
  if (state.socket)
    rmSync(dirname(dirname(state.socket)), { recursive: true, force: true });
  if (state.firstLaunch) console.log(`first launch: ${uninstallFirstLaunch(state, REPO)}`);
  const keepProfile = state.installed || (state.kept !== undefined && !flags.forget);
  if (!keepProfile)
    rmSync(state.kept !== undefined ? dirname(state.home) : state.home, {
      recursive: true,
      force: true,
    });
  const evidence = join(state.dir, "evidence");
  const kept = existsSync(evidence)
    ? readdirSync(evidence, { recursive: true }).length
    : 0;
  console.log(
    `stopped run ${state.id}; ${keepProfile ? `profile kept in ${relative(REPO, state.home)}` : "profile deleted"}; ${kept} evidence entries kept in ${relative(REPO, evidence)}`,
  );
}

const recordTools = { writeState, fail, evidencePath, repo: REPO };

const [role, name] = args;
const needTarget = () =>
  (role && name) || fail(`${command} needs <role> <name>`);

switch (command) {
  case "up":
    await up();
    break;
  case "doctor":
    await doctor();
    break;
  case "restart": {
    const state = readState();
    const env = restartEnvironment(state, { repo: REPO });
    const run = { background, whileAlive, health, startDesktop, relaunched, writeState, fail };
    await restart(args[0], state, env, { ...run, fixtures: FIXTURES });
    break;
  }
  case "down":
    await down();
    break;
  case "title":
    await withMain(readState(), async (page) =>
      console.log(`${await page.title()}\n${page.url()}`),
    );
    break;
  case "click":
    needTarget();
    await withMain(readState(), (page) => clickTarget(target(page, role, name), flags));
    break;
  case "disclose":
    if (!role) fail("disclose needs the summary's words, e.g. disclose Advanced");
    console.log(await withMain(readState(), (page) => disclose(page, role, flags, fail)));
    break;
  case "screen-input":
    await withMain(readState(), page => screenInput(page, args, flags["public-screen"]));
    break;
  case "click-undo":
    needTarget();
    await withMain(readState(), (page) =>
      undoAfter(page, () => target(page, role, name).click(), flags.undo),
    );
    console.log(`clicked ${role} "${name}"; pressed "${flags.undo ?? "Undo"}"`);
    break;
  case "fill":
  case "select":
    needTarget();
    if (command === "select" && args[2] === undefined)
      fail("select needs an option label");
    await withMain(readState(), (page) =>
      setField(target(page, role, name), command, args[2] ?? ""),
    );
    break;
  case "press":
    if (!args[0]) fail("press needs <key>");
    await withMain(readState(), (page) => page.keyboard.press(args[0]));
    break;
  case "wait":
    needTarget();
    await withMain(readState(), async (page) => {
      const found = target(page, role, name).first();
      const until = Date.now() + Number(flags.timeout);
      await found.waitFor({
        state: flags.gone ? "hidden" : "visible",
        timeout: Number(flags.timeout),
      });
      while (flags.enabled && !(await found.isEnabled())) {
        if (Date.now() > until) fail(`${role} "${name}" still disabled`);
        await new Promise((r) => setTimeout(r, 250));
      }
    });
    break;
  case "see":
    if (!args[0]) fail("see needs <text>");
    await withMain(readState(), (page) =>
      page
        .getByText(args[0], { exact: flags.exact })
        .first()
        .waitFor({
          state: flags.gone ? "hidden" : "visible",
          timeout: Number(flags.timeout),
        }),
    );
    break;
  case "text":
    needTarget();
    await withMain(readState(), async (page) =>
      console.log(await target(page, role, name).innerText()),
    );
    break;
  case "count":
    needTarget();
    await withMain(readState(), async (page) =>
      console.log(await target(page, role, name).count()),
    );
    break;
  case "snapshot": {
    const state = readState();
    const file = evidencePath(state, args[0], ".aria.txt");
    await withMain(state, async (page) =>
      writeFileSync(file, await page.locator("body").ariaSnapshot()),
    );
    console.log(relative(REPO, file));
    break;
  }
  case "screenshot": {
    const state = readState();
    const file = evidencePath(state, args[0], ".png");
    await withMain(state, async (page) => {
      if (args[1] && args[2])
        await target(page, args[1], args[2]).first().scrollIntoViewIfNeeded();
      await page.screenshot({ path: file });
    });
    console.log(relative(REPO, file));
    break;
  }
  case "upload":
    if (!args[0] || !args[1])
      fail("upload needs <accessible label> <file path>");
    await withMain(readState(), (page) =>
      // The file input itself: the button that opens it carries the same label.
      page
        .getByLabel(args[0], { exact: true })
        .and(page.locator('input[type="file"]'))
        .setInputFiles(resolve(args[1])),
    );
    break;
  case "fixture":
    await fixtureCommand({ state: readState(), args, rpc, waitFor, fail, evidencePath, token: TOKEN, repo: REPO });
    break;
  case "rpc": {
    if (!args[0]) fail("rpc needs <method>");
    const requestedTimeout = Number(flags.timeout);
    if (!Number.isFinite(requestedTimeout) || requestedTimeout > 2_147_483_647)
      fail("rpc needs a finite --timeout no greater than 2147483647 milliseconds");
    const timeoutMs = Math.max(30_000, requestedTimeout);
    const result = await rpc(
      readState().enginePort,
      args[0],
      JSON.parse(args[1] ?? "{}"),
      timeoutMs,
    );
    console.log(JSON.stringify(result, null, 2));
    break;
  }
  case "fault":
    console.log(await fault({ state: readState(), args, rpc, withMain, fail }));
    break;
  case "reload":
    await withMain(readState(), (page) => page.reload({ waitUntil: "load" }));
    break;
  case "go": {
    const state = readState();
    if (!state.website)
      fail("go is a website run's: the desktop has no address bar");
    if (!args[0]?.startsWith("/"))
      fail("go takes a path at the website, e.g. /account/plan");
    await withMain(state, (page) =>
      page.goto(state.website + args[0], { waitUntil: "load" }),
    );
    break;
  }
  case "say":
  case "say-undo": {
    const words = args.join(" ");
    if (!words) fail(`${command} needs <words>`);
    if (flags["over-app"] !== undefined && !flags["over-app"].trim())
      fail("--over-app needs the exact front app name");
    await withMain(readState(), async (page) => {
      const say = async () => console.log(await sayToWindow(page, words, flags["over-app"]));
      if (command === "say-undo") await undoAfter(page, say, flags.undo);
      else await say();
    });
    if (command === "say-undo")
      console.log(`pressed "${flags.undo ?? "Undo"}"`);
    break;
  }
  case "menu":
    await menuCommand({ state: readState(), args, withMain, evidencePath, fail });
    break;
  case "capsule":
    await capsuleCommand({ state: readState(), args, withMain, evidencePath, fail, desktop: DESKTOP, repo: REPO, timeoutMs: Number(flags.timeout) });
    break;
  case "seed":
    await seed(readState(), rpc, withMain, fail);
    break;
  case "record":
    console.log(await recordCommand(readState(), args, withMain, recordTools));
    break;
  case "publish":
    console.log(publish(args, { fail, root: REPO, upload: flags.upload }).join("\n"));
    break;
  case "explore":
    process.exitCode = await explore(readState(), flags, fail);
    break;
  default:
    console.log(HELP);
}
