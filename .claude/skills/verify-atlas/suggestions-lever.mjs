#!/usr/bin/env node
// The suggestions lever (features/suggestions.md): for a running verify run seeded with one corpus
// user (suggestions-corpus.json), visit each of that user's corpus pages in the real app the way a
// user does and record, per page, what the screen suggests, the suggestion requests the window
// sent over its socket with the engine's answers, the model requests the engine made meanwhile
// (the live-suggestions fixture's evidence), the ground the engine built for the page where this
// code builds one (suggestions_ground.py), a screenshot and the page's accessibility tree. Writes
// <out>/<checkout>-<user>.json and .md.
//
//   node .claude/skills/verify-atlas/suggestions-lever.mjs --user seller --label main \
//     --out <dir> [--shots <dir>] [--run <id>] [<corpus id>…]
//   node .claude/skills/verify-atlas/suggestions-lever.mjs --render <dir>/main-seller.json
import { spawnSync } from "node:child_process";
import { createRequire } from "node:module";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO = resolve(HERE, "../../..");
const TOKEN = "dev";
// The engine's methods whose requests and answers are kept: what a page asks Atlas to suggest,
// by any name a checkout gives it.
const SUGGESTING = /suggest|starter|noticed|routine\.suggestions/i;
// How long a page is given to ask and be answered before its suggestions are read.
const SETTLE_MS = 90_000;
const QUIET_MS = 1500;
const FIRST_LOOK_MS = 2500;

const { values: flags, positionals: wanted } = parseArgs({
  allowPositionals: true,
  options: {
    run: { type: "string" },
    user: { type: "string" },
    label: { type: "string", default: "checkout" },
    out: { type: "string" },
    shots: { type: "string" },
    corpus: { type: "string", default: join(HERE, "suggestions-corpus.json") },
    render: { type: "string" },
  },
});

const fail = (message) => {
  console.error(`suggestions-lever: ${message}`);
  process.exit(1);
};

/** The run, its state and the corpus pages it visits; nothing when only rendering. */
function load() {
  if (flags.render) return {};
  if (!flags.user || !flags.out) fail("give --user <seller|founder> and --out <dir>");
  const runs = join(REPO, ".verify");
  const runId = flags.run ?? readFileSync(join(runs, "latest"), "utf8").trim();
  if (!existsSync(join(runs, runId, "state.json"))) fail(`no run ${runId}`);
  const state = JSON.parse(readFileSync(join(runs, runId, "state.json"), "utf8"));
  const corpus = JSON.parse(readFileSync(flags.corpus, "utf8"));
  const entries = corpus.pages.filter(
    (entry) => entry.user === flags.user && (wanted.length === 0 || wanted.includes(entry.id)),
  );
  if (entries.length === 0) fail(`no corpus page for ${flags.user} among ${wanted.join(", ")}`);
  const world = JSON.parse(readFileSync(join(state.home, "suggestions-world.json"), "utf8"));
  if (world.user !== flags.user)
    fail(`run ${runId} was set up for ${world.user}, not ${flags.user}`);
  return { runId, state, entries, world };
}
const { runId, state, entries, world } = load();

const { chromium } = createRequire(join(REPO, "desktop", "package.json"))("playwright-core");

/** The fixture's model requests so far (empty off the live-suggestions fixture). */
async function modelRequests() {
  try {
    const answer = await fetch(`http://127.0.0.1:${state.enginePort}/verification/evidence`, {
      headers: { Authorization: `Bearer ${TOKEN}` },
    });
    return answer.ok ? (await answer.json()).model_requests ?? [] : [];
  } catch {
    return [];
  }
}

/** The socket frames of the suggestion methods: each request with its answer, by request id. */
function watchSocket(page, frames) {
  const asked = new Map();
  page.on("websocket", (socket) => {
    socket.on("framesent", ({ payload }) => {
      const message = parsed(payload);
      if (message?.method && SUGGESTING.test(message.method)) {
        const frame = { method: message.method, params: message.params, at: Date.now() };
        asked.set(message.id, frame);
        frames.push(frame);
      }
    });
    socket.on("framereceived", ({ payload }) => {
      const message = parsed(payload);
      const frame = message && asked.get(message.id);
      if (!frame) return;
      frame.answered = Date.now();
      frame.result = message.result;
      if (message.error) frame.error = message.error;
      asked.delete(message.id);
    });
  });
  return () => asked.size;
}

function parsed(payload) {
  try {
    return JSON.parse(typeof payload === "string" ? payload : payload.toString());
  } catch {
    return null;
  }
}

const MONTHS = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];
const DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

/** Opens the day `back` days before today on Calendar: earlier months first, then its button. */
async function openDay(page, back) {
  const today = new Date();
  const day = new Date(today.getFullYear(), today.getMonth(), today.getDate() - back);
  const months = (today.getFullYear() - day.getFullYear()) * 12 + today.getMonth() - day.getMonth();
  for (let i = 0; i < months; i++)
    await page.getByRole("button", { name: "Earlier month", exact: true }).click();
  const name = `${DAYS[day.getDay()]}, ${MONTHS[day.getMonth()]} ${day.getDate()},`;
  await page.getByRole("button", { name: new RegExp(`^${name}`) }).click();
}

/** Opens a meeting from Calendar's day pane: its day, its row (unless already open), then
 * `Open the meeting`. */
async function openMeeting(page, title, back) {
  await openDay(page, back);
  const pane = page.getByRole("complementary", { name: "The day", exact: true });
  const escaped = title.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const row = pane.getByRole("button", { name: new RegExp(`${escaped}$`) }).first();
  if ((await row.getAttribute("aria-expanded")) !== "true") await row.click();
  await pane.getByRole("button", { name: "Open the meeting", exact: true }).click();
  await page.getByRole("heading", { name: title, exact: true, level: 1 }).waitFor();
}

function target(page, step) {
  const [role, name] = step.click ?? step.wait ?? step.fill;
  let root = page;
  if (step.in) {
    const split = step.in.indexOf(":");
    root =
      split < 0
        ? page.getByRole(step.in)
        : page.getByRole(step.in.slice(0, split), { name: step.in.slice(split + 1), exact: true });
  }
  const found = root.getByRole(role, { name, exact: step.exact ?? false });
  return step.nth === undefined ? found.first() : found.nth(step.nth);
}

async function drive(page, steps) {
  for (const step of steps) {
    if (step.click) await target(page, step).click({ timeout: 20_000 });
    else if (step.wait) await target(page, step).waitFor({ timeout: step.timeout ?? 20_000 });
    else if (step.fill) await target(page, step).fill(step.value);
    else if (step.press) await page.keyboard.press(step.press);
    else if (step.meeting) await openMeeting(page, step.meeting, step.day ?? 0);
    else if (step.day !== undefined) await openDay(page, step.day);
    else if (step.pause) await page.waitForTimeout(step.pause);
    else throw new Error(`unknown step ${JSON.stringify(step)}`);
  }
}

/** Back to Home with nothing open, as each corpus page's steps begin. */
async function home(page) {
  for (let i = 0; i < 3; i++) await page.keyboard.press("Escape");
  await page
    .getByRole("navigation", { name: "Atlas", exact: true })
    .getByRole("button", { name: "Home", exact: true })
    .click();
  await page.getByRole("main").waitFor();
}

/** Waits until the page's suggestion requests are answered and nothing new is asked a moment. */
async function settle(page, frames, pending, since) {
  await page.waitForTimeout(FIRST_LOOK_MS);
  const until = Date.now() + SETTLE_MS;
  let quietSince = Date.now();
  let seen = frames.length;
  while (Date.now() < until) {
    if (frames.length !== seen || pending() > 0) {
      seen = frames.length;
      quietSince = Date.now();
    } else if (Date.now() - quietSince >= QUIET_MS) break;
    await page.waitForTimeout(250);
  }
  return frames.filter((frame) => frame.at >= since);
}

/** What the screen suggests: the "Things to say" group, every say or ask hint (a quoted key, or a
 * key just after "say" or "ask"), the new chat's rows and chips, the work pages' starts and
 * Atlas noticed tiles, the apps an area offers and why, and the regions the corpus entry names. */
function onScreen(page, capture) {
  return page.evaluate((regions) => {
    const main = document.querySelector("main") ?? document.body;
    const text = (node) => (node?.innerText ?? node?.textContent ?? "").replace(/\s+/g, " ").trim();
    const name = (node) => node.getAttribute("aria-label") || text(node);
    const visible = (node) => node.getClientRects().length > 0;
    const labelled = (label) =>
      [...main.querySelectorAll("[aria-label],[aria-labelledby]")].filter((node) => {
        if (node.getAttribute("aria-label") === label) return true;
        const by = node.getAttribute("aria-labelledby");
        return !!by && by.split(" ").some((id) => text(document.getElementById(id)) === label);
      });
    const say = [...main.querySelectorAll('[role="group"][aria-label="Things to say"] button')]
      .filter(visible)
      .map((button) => ({ label: text(button).replace(/^“|”$/g, ""), ask: button.title || null }));
    const hints = [];
    for (const button of main.querySelectorAll("button")) {
      if (!visible(button)) continue;
      const words = text(button);
      let before = "";
      for (let node = button.previousSibling; node && before.length < 60; node = node.previousSibling)
        before = text(node) + " " + before;
      const quoted = /^“.*”$/.test(words);
      if (quoted || /\b(say|ask)\s*$/i.test(before.trim()))
        hints.push({ words: words.replace(/^“|”$/g, ""), before: before.trim().slice(-120) });
    }
    const listed = (label) =>
      labelled(label).flatMap((list) =>
        [...list.querySelectorAll("button")].filter(visible).map((button) => name(button)),
      );
    const regionTexts = Object.fromEntries(
      regions.map(([role, label]) => [
        `${role}:${label}`,
        labelled(label).map((node) => text(node).slice(0, 2000)),
      ]),
    );
    // An app an area offers: its name is its label, and what it would bring is its tooltip.
    const connectLines = [...main.querySelectorAll("[data-connect-tile]")].map((tile) => ({
      app: tile.getAttribute("aria-label"),
      line: tile.getAttribute("title"),
    }));
    return {
      title: document.title,
      say,
      hints,
      from_your_day: listed("From your day"),
      or_try: listed("Or try"),
      starts: listed("What Atlas does here"),
      noticed: labelled("Atlas noticed")
        .flatMap((region) => [...region.querySelectorAll("li button")].map((b) => name(b)))
        .filter((value, index, all) => all.indexOf(value) === index),
      connect_lines: connectLines,
      regions: regionTexts,
    };
  }, capture);
}

/** Scrolls the first suggestion into view, so the picture frames it. */
async function frame(page) {
  for (const selector of [
    '[role="group"][aria-label="Things to say"]',
    '[aria-labelledby] li button[data-raw="row"]',
  ]) {
    const found = page.locator(`main ${selector}`).first();
    if (await found.count()) {
      await found.scrollIntoViewIfNeeded().catch(() => {});
      return;
    }
  }
  const quoted = page.locator("main button").filter({ hasText: /^“.*”$/ }).first();
  if (await quoted.count()) await quoted.scrollIntoViewIfNeeded().catch(() => {});
}

/** The ground this checkout's engine builds for the page's suggestion requests
 * (suggestions_ground.py); on code that builds none, what it says instead. */
function ground(requests) {
  const ran = spawnSync(
    "uv",
    ["run", "python", join(HERE, "suggestions_ground.py")],
    {
      cwd: REPO,
      env: { ...process.env, ATLAS_HOME: state.home },
      input: JSON.stringify(requests.map((frame) => ({ method: frame.method, params: frame.params }))),
      encoding: "utf8",
    },
  );
  if (ran.status !== 0) return { status: "failed", error: ran.stderr.trim().slice(-2000) };
  try {
    return JSON.parse(ran.stdout);
  } catch {
    return { status: "failed", error: ran.stdout.slice(-2000) };
  }
}

function commit() {
  const head = spawnSync("git", ["rev-parse", "--short", "HEAD"], { cwd: REPO, encoding: "utf8" });
  return head.stdout.trim();
}

const shown = (page) =>
  [
    ...page.screen.say.map((chip) => `Say “${chip.label}”`),
    ...page.screen.hints
      .filter((hint) => !page.screen.say.some((chip) => chip.label === hint.words))
      .map((hint) => `“${hint.words}”`),
    ...page.screen.from_your_day.map((row) => `Day: ${row}`),
    ...page.screen.noticed.map((tile) => `Noticed: ${tile}`),
    ...(page.screen.or_try ?? []).map((chip) => `Try: ${chip}`),
    ...((page.screen.starts ?? []).length
      ? [`Starts: ${page.screen.starts.slice(0, 5).join(" · ")}${page.screen.starts.length > 5 ? " …" : ""}`]
      : []),
  ].join("<br>") || "none";

function markdown(result) {
  const rows = result.pages.map((page) => {
    const asked = page.requests.length
      ? page.requests
          .map((frame) => `${frame.method}${frame.error ? " (error)" : frame.answered ? "" : " (no answer)"}`)
          .join(", ")
      : "none";
    const cell = (value) => String(value).replace(/\|/g, "\\|").replace(/\n/g, " ");
    return `| ${page.id} | ${cell(page.page)} | ${cell(shown(page))} | ${asked} | ${cell(page.ground.status ?? "built")} | ${page.error ? cell(page.error) : ""} |`;
  });
  return [
    `# Suggestions on ${result.label} (${result.commit}), ${result.user}`,
    "",
    `Run \`${result.run}\`, ${result.started}. Live model: the words are what it returned this time.`,
    "",
    "| Page | What it is | What the screen suggests | Requests sent | Ground | Problem |",
    "|---|---|---|---|---|---|",
    ...rows,
    "",
  ].join("\n");
}

async function main() {
  mkdirSync(flags.out, { recursive: true });
  const shots = flags.shots ?? join(flags.out, `${flags.label}-${flags.user}`);
  mkdirSync(shots, { recursive: true });
  const browser = await chromium.connectOverCDP(`http://127.0.0.1:${state.cdpPort}`);
  const page = browser
    .contexts()
    .flatMap((context) => context.pages())
    .find((one) => one.url().startsWith("file://") && one.url().endsWith("/out/renderer/index.html"));
  if (!page) fail("the main window isn't open; run doctor");
  const frames = [];
  const pending = watchSocket(page, frames);
  console.log("reloading the window so its socket is watched from its start");
  await page.reload({ waitUntil: "load" });
  await page.getByRole("navigation", { name: "Atlas", exact: true }).waitFor({ timeout: 60_000 });
  const result = {
    label: flags.label,
    commit: commit(),
    user: flags.user,
    run: runId,
    world,
    started: new Date().toISOString(),
    pages: [],
  };
  let modelSeen = (await modelRequests()).length;
  for (const entry of entries) {
    const visit = { id: entry.id, page: entry.page, kind: entry.kind, facts: entry.facts, wrong: entry.wrong };
    const since = Date.now();
    try {
      await home(page);
      await drive(page, entry.steps);
      visit.requests = await settle(page, frames, pending, since);
      visit.screen = await onScreen(page, entry.capture ?? []);
      await frame(page);
      const shot = join(shots, `${entry.id}.png`);
      await page.screenshot({ path: shot });
      visit.screenshot = shot;
      visit.aria = await page.locator("main").ariaSnapshot().catch(() => "");
    } catch (error) {
      visit.error = String(error.message ?? error).split("\n")[0];
      visit.requests ??= frames.filter((one) => one.at >= since);
      visit.screen ??= { say: [], hints: [], from_your_day: [], or_try: [], starts: [], noticed: [] };
      await page.screenshot({ path: join(shots, `${entry.id}.png`) }).catch(() => {});
    }
    const models = await modelRequests();
    visit.model_requests = models.slice(modelSeen);
    modelSeen = models.length;
    visit.ground = ground(visit.requests);
    result.pages.push(visit);
    console.log(`${entry.id}: ${visit.error ? `FAILED ${visit.error}` : shown(visit).replace(/<br>/g, " · ")}`);
  }
  await browser.close();
  const base = join(flags.out, `${flags.label}-${flags.user}`);
  writeFileSync(`${base}.json`, JSON.stringify(result, null, 2));
  writeFileSync(`${base}.md`, markdown(result));
  console.log(`wrote ${base}.json, ${base}.md and ${entries.length} pictures in ${shots}`);
}

if (flags.render) {
  const markdownFile = flags.render.replace(/\.json$/, ".md");
  writeFileSync(markdownFile, markdown(JSON.parse(readFileSync(flags.render, "utf8"))));
  console.log(`wrote ${markdownFile}`);
} else await main();
