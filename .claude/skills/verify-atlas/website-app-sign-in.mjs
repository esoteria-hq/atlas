// The Mac app's sign-in against a website run's gateway, which no app is pointed at in a run
// (`up --website`; features/website.md, Invite links):
//
//   node .claude/skills/verify-atlas/website-app-sign-in.mjs ["<computer name>"]
//
// Does what the app does around the browser: makes a verifier and its challenge, opens
// /desktop/authorize in the run's signed-in browser, which asks "Sign in to Atlas on <computer>?",
// and presses Sign in; catches the loopback return (no app listens on it), then trades its code at
// POST /desktop/token over real HTTP, once, and again to show a code works once. Saves
// evidence/invite/desktop-authorize.png. The Device's key is never printed.
import { createHash, randomBytes } from "node:crypto";
import { mkdirSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const REPO = join(dirname(fileURLToPath(import.meta.url)), "../../..");
const computer = process.argv[2] ?? "Priya's MacBook";
const runs = join(REPO, ".verify");
const run = join(runs, readFileSync(join(runs, "latest"), "utf8").trim());
const state = JSON.parse(readFileSync(join(run, "state.json"), "utf8"));
if (!state.website) {
  console.error("website-app-sign-in: the latest run isn't a website run (up --website)");
  process.exit(1);
}
const verifier = randomBytes(32).toString("base64url");
const challenge = createHash("sha256").update(verifier).digest("base64url");
const loopback = "http://127.0.0.1:53111";
const back = `${loopback}/atlas-signed-in`;
const asked = new URLSearchParams({ challenge, return: back, state: "s-1", name: computer });

const { chromium } = createRequire(join(REPO, "desktop", "package.json"))("playwright-core");
const browser = await chromium.connectOverCDP(`http://127.0.0.1:${state.cdpPort}`);
let returned = null;
try {
  const context = browser.contexts()[0];
  await context.route(`${loopback}/**`, (route) => {
    returned = new URL(route.request().url());
    return route.fulfill({ status: 200, body: "the app's loopback, caught by website-app-sign-in" });
  });
  const page = await context.newPage();
  await page.goto(`${state.website}/desktop/authorize?${asked}`);
  console.log(`asked: ${(await page.locator("h1").innerText()).trim()}`);
  const shot = join(run, "evidence", "invite", "desktop-authorize.png");
  mkdirSync(dirname(shot), { recursive: true });
  await page.screenshot({ path: shot });
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.waitForURL((url) => url.href.startsWith(loopback));
  await page.close();
  await context.unroute(`${loopback}/**`);
} finally {
  await browser.close();
}
console.log(`back at the app's loopback: state ${returned.searchParams.get("state")}, a code`);
const trade = () =>
  fetch(`${state.website}/desktop/token`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ code: returned.searchParams.get("code"), verifier, return: back }),
  });
const first = await trade();
const made = await first.json();
console.log(
  `POST /desktop/token: ${first.status}, device ${made.device_id ?? "-"}, key ${made.key ? "given" : "none"}`,
);
const again = await trade();
console.log(`the same code again: ${again.status} ${JSON.stringify(await again.json())}`);
