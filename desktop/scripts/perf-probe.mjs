#!/usr/bin/env node
// The desktop's performance probe (Apple HIG audit, section 2 "Measure first"): launches a built
// desktop checkout with playwright-core's Electron driver, each launch in a throwaway ATLAS_HOME,
// and measures startup, idle CPU, keystroke latency in the composer and the renderer bundle.
// Not wired into CI. Usage:
//
//   node scripts/perf-probe.mjs <desktop-dir> <out.json> [--runs 5] [--idle 20] [--keys 200]
//                               [--only startup,idle,keys,bundle]
//
// <desktop-dir> is a desktop/ checkout that has been built (`bun run build`), with its
// node_modules. One JSON object goes to stdout and to <out.json>. Every Electron it opens is
// closed before it exits. The idle probe brings Finder to the front for its blurred state.
// Node globals here; the page globals are used only inside functions run in the window.
/* global console, process, setTimeout, performance, window, document, PerformanceObserver, requestAnimationFrame */
import { execFileSync } from "node:child_process";
import { randomBytes, randomUUID } from "node:crypto";
import {
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  readdirSync,
  rmSync,
  statSync,
  writeFileSync,
} from "node:fs";
import { createRequire } from "node:module";
import { cpus, loadavg, tmpdir } from "node:os";
import { basename, dirname, join, resolve } from "node:path";
import { parseArgs } from "node:util";
import { gzipSync } from "node:zlib";

const { values: flags, positionals } = parseArgs({
  allowPositionals: true,
  options: {
    runs: { type: "string", default: "5" },
    idle: { type: "string", default: "20" },
    keys: { type: "string", default: "200" },
    only: { type: "string", default: "startup,idle,keys,bundle" },
  },
});
const [desktopArg, outArg] = positionals;
if (!desktopArg || !outArg) {
  console.error(
    "usage: node scripts/perf-probe.mjs <desktop-dir> <out.json> [--runs 5] [--idle 20] [--keys 200] [--only startup,idle,keys,bundle]",
  );
  process.exit(2);
}
const DESKTOP = resolve(desktopArg);
const OUT = resolve(outArg);
const RUNS = Number(flags.runs);
const IDLE_S = Number(flags.idle);
const KEYS = Number(flags.keys);
const ONLY = new Set(flags.only.split(","));
if (!existsSync(join(DESKTOP, "out", "main", "index.js")))
  throw new Error(`${DESKTOP} has no build: run \`bun run build\` there first`);

const need = createRequire(join(DESKTOP, "package.json"));
const { _electron } = need("playwright-core");
const ELECTRON = need("electron");

const wait = (ms) => new Promise((done) => setTimeout(done, ms));
const median = (xs) => {
  const s = [...xs].sort((a, b) => a - b);
  const m = s.length >> 1;
  return s.length ? (s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2) : null;
};
const quantile = (xs, q) => {
  const s = [...xs].sort((a, b) => a - b);
  return s.length ? s[Math.min(s.length - 1, Math.ceil(q * s.length) - 1)] : null;
};
const round = (n, places = 1) => (n === null ? null : Math.round(n * 10 ** places) / 10 ** places);
const isMain = (url) => url.startsWith("file://") && !url.includes("#capsule");

// --- one throwaway Atlas ----------------------------------------------------------------------

/** A profile: onboarded (Home) or fresh (onboarding); files off, as verify-atlas seeds one. */
function profile({ onboarded, drafts }) {
  const home = mkdtempSync(join(tmpdir(), "atlas-probe-"));
  if (onboarded)
    writeFileSync(
      join(home, "desktop-state.json"),
      JSON.stringify({ onboarded: true, grants_seen: [] }),
    );
  writeFileSync(
    join(home, "device.json"),
    JSON.stringify({ device_id: randomUUID(), connectors: [], folders_off: [] }),
  );
  if (drafts) writeFileSync(join(home, "drafts.json"), drafts);
  return home;
}

// Startup is timed from inside the app without touching its code: `-r` loads HOOK in main before
// the app's own entry; it registers PRELOAD for every frame, which watches the page from its own
// world and reports over IPC. Nothing is added to the page's DOM or its main world.
const HOOK = `const { app, ipcMain, session } = require("electron");
const probe = (globalThis.__perfProbe = { hookAt: Date.now(), marks: [] });
ipcMain.on("perf-probe", (event, mark) => probe.marks.push({ url: event.sender.getURL(), ...mark }));
app.on("browser-window-created", (_, win) => {
  win.once("ready-to-show", () => probe.marks.push({ kind: "readyToShow", url: win.webContents.getURL(), epoch: Date.now() }));
  win.once("show", () => probe.marks.push({ kind: "shown", url: win.webContents.getURL(), epoch: Date.now() }));
});
app.whenReady().then(() => session.defaultSession.registerPreloadScript({ type: "frame", id: "perf-probe", filePath: process.env.PERF_PROBE_PRELOAD }));
`;
const PRELOAD = `const { ipcRenderer } = require("electron");
const send = (kind, extra) => ipcRenderer.send("perf-probe", { kind, ms: performance.now(), epoch: performance.timeOrigin + performance.now(), ...extra });
const seen = new Set();
const watch = [["rail", 'nav[aria-label="Atlas"]'], ["h1", "h1"]];
const check = () => {
  for (const [kind, selector] of watch) {
    if (seen.has(kind) || !document.querySelector(selector)) continue;
    seen.add(kind);
    send(kind);
    requestAnimationFrame(() => send(kind + "Frame"));
  }
};
new MutationObserver(check).observe(document, { childList: true, subtree: true });
document.fonts.addEventListener("loadingdone", (event) => {
  for (const face of event.fontfaces) if (/Plus Jakarta Sans/.test(face.family)) send("font", { weight: String(face.weight) });
});
`;
const instruments = mkdtempSync(join(tmpdir(), "atlas-probe-hook-"));
writeFileSync(join(instruments, "hook.cjs"), HOOK);
writeFileSync(join(instruments, "preload.cjs"), PRELOAD);

async function launch(home) {
  const env = {
    ...process.env,
    ATLAS_HOME: home,
    PERF_PROBE_PRELOAD: join(instruments, "preload.cjs"),
  };
  delete env.ELECTRON_RENDERER_URL;
  const startedAt = Date.now();
  const app = await _electron.launch({
    executablePath: ELECTRON,
    args: ["-r", join(instruments, "hook.cjs"), DESKTOP],
    cwd: DESKTOP,
    env,
    timeout: 60_000,
  });
  const win = await mainWindow(app);
  return { app, win, startedAt };
}

/** The main window's page, whether it opened before or after the driver attached. */
async function mainWindow(app) {
  const until = Date.now() + 60_000;
  for (;;) {
    const found = app.windows().find((page) => isMain(page.url()));
    if (found) return found;
    if (Date.now() > until) throw new Error("the main window never opened");
    await Promise.race([
      app.waitForEvent("window", { timeout: 1_000 }).catch(() => null),
      wait(50),
    ]);
  }
}

async function close(run) {
  if (!run) return;
  const { app } = run;
  const pid = app.process().pid;
  await Promise.race([app.close().catch(() => undefined), wait(10_000)]);
  try {
    process.kill(pid, 0);
    process.kill(pid, "SIGKILL");
  } catch {
    // Already gone.
  }
}

async function withAtlas(options, act) {
  const home = profile(options);
  let run = null;
  try {
    run = await launch(home);
    return await act(run);
  } finally {
    await close(run);
    rmSync(home, { recursive: true, force: true });
  }
}

// --- A. startup -------------------------------------------------------------------------------

async function startupOnce(onboarded) {
  const want = onboarded ? "rail" : "h1";
  return withAtlas({ onboarded }, async ({ app, startedAt }) => {
    const marks = async () => (await app.evaluate(() => globalThis.__perfProbe)).marks;
    const mainMark = (all, kind) => all.find((m) => m.kind === kind && isMain(m.url));
    const until = Date.now() + 60_000;
    let all = await marks();
    while (!(mainMark(all, want + "Frame") && mainMark(all, "shown")) && Date.now() < until) {
      await wait(100);
      all = await marks();
    }
    // Fonts load after the first frame; give them a moment, then read everything.
    await wait(1_500);
    all = await marks();
    const seen = mainMark(all, want);
    const frame = mainMark(all, want + "Frame");
    const shown = mainMark(all, "shown");
    if (!seen || !frame || !shown) throw new Error(`no ${want} within a minute`);
    const font = (weight) =>
      all.find((m) => m.kind === "font" && isMain(m.url) && m.weight === weight);
    return {
      // On screen once the window is shown and a frame has drawn the element.
      visibleMs: Math.round(Math.max(frame.epoch, shown.epoch) - startedAt),
      rendererCommitMs: Math.round(seen.ms),
      rendererFrameMs: Math.round(frame.ms),
      windowShownMs: Math.round(shown.epoch - startedAt),
      satoshi400LoadedMs: font("400") ? Math.round(font("400").ms) : null,
      satoshi500LoadedMs: font("500") ? Math.round(font("500").ms) : null,
    };
  });
}

async function startup() {
  const home = [];
  const onboarding = [];
  for (let i = 0; i < RUNS; i++) {
    home.push(await startupOnce(true));
    onboarding.push(await startupOnce(false));
  }
  const keys = [
    "visibleMs",
    "rendererCommitMs",
    "rendererFrameMs",
    "windowShownMs",
    "satoshi400LoadedMs",
    "satoshi500LoadedMs",
  ];
  const summary = (runs, what) => ({
    what,
    runs: runs.length,
    median: Object.fromEntries(
      keys.map((k) => [k, median(runs.map((r) => r[k]).filter((n) => n !== null))]),
    ),
    each: runs,
  });
  return {
    method:
      "Electron (playwright-core _electron), the built app, a fresh ATLAS_HOME per launch, no engine; instrumented from outside the app's code (a main-process -r hook and a frame preload registered on the default session, reporting over IPC). visibleMs: from the launch() call (node clock) to the later of the window's 'show' event and the first animation frame with the element in the DOM. rendererCommitMs / rendererFrameMs: the element's insertion and its first frame on the page's clock (from navigation start). windowShownMs: launch() to the main window's 'show' (ready-to-show). satoshi*LoadedMs: document.fonts loadingdone for that weight, page clock.",
    home: summary(
      home,
      "the rail (nav[aria-label=Atlas]) on Home: the profile is seeded onboarded with no permissions seen, so the window lands on Home",
    ),
    onboarding: summary(
      onboarding,
      "the first meaningful paint of onboarding (its h1): a fresh ATLAS_HOME lands on onboarding, which draws no rail",
    ),
  };
}

// --- B. idle CPU ------------------------------------------------------------------------------

const METRICS = ({ app, BrowserWindow }) => {
  const main = BrowserWindow.getAllWindows().find(
    (w) => !w.webContents.getURL().includes("#capsule"),
  );
  const capsule = BrowserWindow.getAllWindows().find((w) =>
    w.webContents.getURL().includes("#capsule"),
  );
  return {
    at: Date.now(),
    mainPid: main ? main.webContents.getOSProcessId() : null,
    capsulePid: capsule ? capsule.webContents.getOSProcessId() : null,
    metrics: app.getAppMetrics().map((m) => ({
      pid: m.pid,
      type: m.type,
      percent: m.cpu.percentCPUUsage,
      cumulative: m.cpu.cumulativeCPUUsage ?? null,
    })),
  };
};

async function idleWindow(app, seconds) {
  const first = await app.evaluate(METRICS);
  await wait(seconds * 1000);
  const last = await app.evaluate(METRICS);
  const span = (last.at - first.at) / 1000;
  const of = (pid) => {
    const a = first.metrics.find((m) => m.pid === pid);
    const b = last.metrics.find((m) => m.pid === pid);
    if (!b) return null;
    return {
      // percentCPUUsage: the share since the previous call (the window's start), of all cores.
      percentCPUUsage: round(b.percent, 2),
      // The same window from cumulative CPU seconds: percent of one core.
      fromCumulative:
        a && a.cumulative !== null && b.cumulative !== null
          ? round(((b.cumulative - a.cumulative) / span) * 100, 2)
          : null,
    };
  };
  const gpu = last.metrics.find((m) => m.type === "GPU");
  const browser = last.metrics.find((m) => m.type === "Browser");
  return {
    seconds: round(span, 1),
    mainRenderer: of(last.mainPid),
    capsuleRenderer: of(last.capsulePid),
    gpu: gpu ? of(gpu.pid) : null,
    browser: browser ? of(browser.pid) : null,
  };
}

async function idle() {
  return withAtlas({ onboarded: true }, async ({ app, win }) => {
    await win.waitForSelector('nav[aria-label="Atlas"]', { state: "visible" });
    const focus = () =>
      app.evaluate(({ app, BrowserWindow }) => {
        const w = BrowserWindow.getAllWindows().find(
          (x) => !x.webContents.getURL().includes("#capsule"),
        );
        w.show();
        app.focus({ steal: true });
        w.focus();
        return w.isFocused();
      });
    await focus();
    await wait(5_000); // Let launch work settle before the first window.
    const focusedAtStart = await focus();
    const focused = await idleWindow(app, IDLE_S);
    execFileSync("osascript", ["-e", 'tell application "Finder" to activate']);
    await wait(1_000);
    const state = () =>
      app.evaluate(({ BrowserWindow }) => {
        const w = BrowserWindow.getAllWindows().find(
          (x) => !x.webContents.getURL().includes("#capsule"),
        );
        return { focused: w.isFocused(), visible: w.isVisible() };
      });
    const blurredState = await state();
    const blurred = await idleWindow(app, IDLE_S);
    await app.evaluate(({ BrowserWindow }) =>
      BrowserWindow.getAllWindows()
        .find((x) => !x.webContents.getURL().includes("#capsule"))
        .hide(),
    );
    await wait(1_000);
    const hiddenState = await state();
    const hidden = await idleWindow(app, IDLE_S);
    return {
      method: `Electron, the built app on Home (no engine, so Home's empty state and offline banner). app.getAppMetrics() per process over ${IDLE_S} s per state, after 5 s settling: percentCPUUsage is Electron's share of the whole machine (all ${cpus().length} cores), fromCumulative is the same window from cumulativeCPUUsage as percent of one core (the Activity Monitor scale). Blurred: Finder activated by osascript, the window still visible. Hidden: BrowserWindow.hide().`,
      focused: { ...focused, windowFocused: focusedAtStart },
      blurredVisible: { ...blurred, window: blurredState },
      hidden: { ...hidden, window: hiddenState },
    };
  });
}

// --- C. keystroke latency in the composer ------------------------------------------------------

const SESSION = "perf-probe";

/** drafts.json as main's DraftStore writes it: the session's draft with `count` files of `mb` MB
 * each, their bytes base64 (`desktop/src/main/drafts.ts`). */
function draftsWith(count, mb) {
  if (!count) return null;
  const files = [];
  for (let i = 0; i < count; i++)
    files.push({
      name: `probe-${i + 1}.bin`,
      type: "application/octet-stream",
      modified: Date.now(),
      bytes: randomBytes(mb * 1024 * 1024).toString("base64"),
    });
  return JSON.stringify({ [SESSION]: { text: "", files } });
}

/** In the page: the Event Timing API's entries for key events (durationThreshold 16, its floor),
 * and for every keydown the time to the next frame after it (all keystrokes, under 16 ms too). */
const KEY_OBSERVER = () => {
  window.__probe = { events: [], frames: [] };
  new PerformanceObserver((list) => {
    for (const e of list.getEntries())
      if (["keydown", "keypress", "input", "keyup", "beforeinput"].includes(e.name))
        window.__probe.events.push({
          name: e.name,
          id: e.interactionId,
          duration: e.duration,
          start: e.startTime,
          processing: e.processingEnd - e.processingStart,
        });
  }).observe({ type: "event", durationThreshold: 16, buffered: false });
  document.addEventListener(
    "keydown",
    (event) => {
      const at = event.timeStamp;
      requestAnimationFrame(() =>
        setTimeout(() => window.__probe.frames.push(performance.now() - at), 0),
      );
    },
    { capture: true },
  );
};

async function keysOnce(label, count, mb) {
  return withAtlas({ onboarded: true, drafts: draftsWith(count, mb) }, async ({ app, win }) => {
    await win.waitForSelector('nav[aria-label="Atlas"]', { state: "visible", timeout: 120_000 });
    // The Session page, as a task notification opens it (main's `atlas:task-open`): with no
    // engine nothing loads in it, but its composer is the real one, saving each keystroke.
    await app.evaluate(({ BrowserWindow }, session) => {
      const w = BrowserWindow.getAllWindows().find(
        (x) => !x.webContents.getURL().includes("#capsule"),
      );
      w.show();
      w.focus();
      w.webContents.send("atlas:task-open", { session_id: session });
    }, SESSION);
    const box = win.getByRole("textbox", { name: "Message Atlas" });
    await box.waitFor({ state: "visible", timeout: 60_000 });
    const chips = await win.evaluate(
      () => document.querySelectorAll('[aria-label^="Take probe-"]').length,
    );
    await box.click();
    // Typed once launch work is done (pages loading while idle, drafts read), so a case measures
    // the composer's own cost per keystroke.
    await wait(3_000);
    await win.evaluate(KEY_OBSERVER);
    const text = "The quick brown fox jumps over the lazy dog. ".repeat(10).slice(0, KEYS);
    const budget = Date.now() + 120_000;
    const pressMs = [];
    for (const ch of text) {
      if (Date.now() > budget) break;
      const t = Date.now();
      await win.keyboard.type(ch);
      pressMs.push(Date.now() - t);
      await wait(30);
    }
    await wait(500);
    const { events, frames } = await win.evaluate(() => window.__probe);
    const typed = pressMs.length;
    // One interaction per keystroke: its longest key event; a keystroke with none stayed under 16.
    const byId = new Map();
    for (const e of events) if (e.id) byId.set(e.id, Math.max(byId.get(e.id) ?? 0, e.duration));
    const over = [...byId.values()];
    const upper = [...over, ...Array(Math.max(0, typed - over.length)).fill(16)];
    const saved = await win.evaluate(
      () => document.querySelector('textarea[aria-label="Message Atlas"]')?.value.length ?? 0,
    );
    return {
      label,
      attachments: count ? `${count} x ${mb} MB` : "none",
      keystrokes: typed,
      fullRun: typed === text.length,
      textInBox: saved,
      attachmentElementsSeen: chips,
      eventTiming: {
        note: "Event Timing reports only events of 16 ms or more; keystrokes with no entry count as 16 here, so p50/p95 are upper bounds when most stay under it",
        keystrokesOver16: over.length,
        p50: quantile(upper, 0.5),
        p95: quantile(upper, 0.95),
        max: upper.length ? Math.max(...upper) : null,
      },
      keyToNextFrame: {
        note: "keydown's timeStamp to the first task after the next animation frame, every keystroke",
        p50: round(quantile(frames, 0.5)),
        p95: round(quantile(frames, 0.95)),
        max: round(frames.length ? Math.max(...frames) : null),
      },
      driverPressMs: {
        note: "wall time of each key press as the driver waited on it (the renderer blocks on the save)",
        p50: quantile(pressMs, 0.5),
        p95: quantile(pressMs, 0.95),
        max: pressMs.length ? Math.max(...pressMs) : null,
      },
    };
  });
}

async function keys() {
  const cases = [];
  for (const [label, count, mb] of [
    ["a", 0, 0],
    ["b", 1, 5],
    ["c", 10, 25],
  ]) {
    try {
      cases.push(await keysOnce(label, count, mb));
    } catch (error) {
      cases.push({
        label,
        attachments: count ? `${count} x ${mb} MB` : "none",
        error: String(error),
      });
    }
  }
  return {
    method: `Electron, the built app; the Session page opened by main's atlas:task-open with no engine; its composer (textarea "Message Atlas") typed ${KEYS} characters, 30 ms apart, by the driver, 3 s after it opened. Attachments are seeded in ATLAS_HOME/drafts.json under that session's key exactly as main's DraftStore stores them (base64 bytes), so every keystroke's draft save reads and rewrites them. A case stops after 120 s of typing.`,
    cases,
  };
}

// --- D. bundle --------------------------------------------------------------------------------

function bundle() {
  const assets = join(DESKTOP, "out", "renderer", "assets");
  const html = readFileSync(join(DESKTOP, "out", "renderer", "index.html"), "utf8");
  const entry = basename(/src="\.\/assets\/([^"]+\.js)"/.exec(html)?.[1] ?? "");
  const files = readdirSync(assets).filter((f) => f.endsWith(".js"));
  const kb = (n) => round(n / 1024, 1);
  const sizes = Object.fromEntries(
    files.map((f) => {
      const bytes = readFileSync(join(assets, f));
      return [f, { rawKB: kb(bytes.length), gzipKB: kb(gzipSync(bytes, { level: 9 }).length) }];
    }),
  );
  /** A chunk and everything it imports statically (dynamic import() calls excluded). */
  const closure = (start) => {
    const seen = new Set();
    const visit = (f) => {
      if (seen.has(f) || !sizes[f]) return;
      seen.add(f);
      const src = readFileSync(join(assets, f), "utf8");
      for (const m of src.matchAll(
        /(?:import|export)\s*(?:[\w$*{}\s,]*?from\s*)?["']\.\/([\w.-]+\.js)["']/g,
      ))
        visit(m[1]);
    };
    visit(start);
    return [...seen];
  };
  const total = (list) => ({
    files: list,
    rawKB: round(
      list.reduce((n, f) => n + sizes[f].rawKB, 0),
      1,
    ),
    gzipKB: round(
      list.reduce((n, f) => n + sizes[f].gzipKB, 0),
      1,
    ),
  });
  const mainChunk = files.find((f) => /^MainWindow-.*\.js$/.test(f));
  const capsuleChunk = files.find((f) => /^Capsule-.*\.js$/.test(f));
  const entryClosure = closure(entry);
  const mainWindowFirst = [...new Set([...entryClosure, ...(mainChunk ? closure(mainChunk) : [])])];
  const capsuleFirst = [
    ...new Set([...entryClosure, ...(capsuleChunk ? closure(capsuleChunk) : [])]),
  ];
  const all = Object.values(sizes);
  return {
    method:
      "out/renderer/assets/*.js sizes, raw and gzip -9 (node zlib). The entry is the script index.html loads; the first loads are the entry and the main window's (or capsule's) chunk with their static imports.",
    entryChunk: { file: entry, ...sizes[entry] },
    mainWindowChunk: mainChunk ? { file: mainChunk, ...sizes[mainChunk] } : null,
    mainWindowFirstLoad: total(mainWindowFirst),
    capsuleFirstLoad: total(capsuleFirst),
    allJs: {
      files: files.length,
      rawKB: round(
        all.reduce((n, s) => n + s.rawKB, 0),
        1,
      ),
      gzipKB: round(
        all.reduce((n, s) => n + s.gzipKB, 0),
        1,
      ),
    },
    chunks: Object.fromEntries(Object.entries(sizes).sort((a, b) => b[1].rawKB - a[1].rawKB)),
  };
}

// --- the run ----------------------------------------------------------------------------------

const git = (args) => {
  try {
    return execFileSync("git", args, { cwd: DESKTOP, encoding: "utf8" }).trim();
  } catch {
    return null;
  }
};
const result = {
  probe: "desktop/scripts/perf-probe.mjs",
  desktop: DESKTOP,
  commit: git(["rev-parse", "HEAD"]),
  dirty: git(["status", "--porcelain", "--", "."]) ? true : false,
  builtAt: statSync(join(DESKTOP, "out", "renderer", "index.html")).mtime.toISOString(),
  electron: need("electron/package.json").version,
  machine: {
    cpu: cpus()[0]?.model ?? null,
    cores: cpus().length,
    loadAvgAtStart: loadavg().map((n) => round(n, 1)),
  },
  startedAt: new Date().toISOString(),
};
if (ONLY.has("bundle")) result.bundle = bundle();
if (ONLY.has("startup")) result.startup = await startup();
if (ONLY.has("idle")) result.idleCpu = await idle();
if (ONLY.has("keys")) result.keystrokes = await keys();
result.machine.loadAvgAtEnd = loadavg().map((n) => round(n, 1));
result.finishedAt = new Date().toISOString();
rmSync(instruments, { recursive: true, force: true });
mkdirSync(dirname(OUT), { recursive: true });
writeFileSync(OUT, JSON.stringify(result, null, 2) + "\n");
console.log(JSON.stringify(result, null, 2));
