// A website run's page as a phone or another computer opens it, which the driver's one window
// can't be (`up --website`; features/website.md, Invite links):
//
//   node .claude/skills/verify-atlas/website-view.mjs <path> <evidence name> <phone|mac|desktop> [--signed-in] [--dark]
//
// Opens <path> at the run's website in a fresh, signed-out browser (or, with --signed-in, beside
// the run's own signed-in window), at an iPhone's 390 px and user agent, or a Mac's or a Linux
// desktop's 1440 px; prints the status, title, words and links, and saves a full-page screenshot
// to evidence/<evidence name>.png, in the light look or, with --dark, the dark. A page answered with an error status (main's 401 for an
// unknown path) is screenshotted as Chrome shows it.
import { mkdirSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const REPO = join(dirname(fileURLToPath(import.meta.url)), "../../..");
const [path, name, as] = process.argv.slice(2);
const signedIn = process.argv.includes("--signed-in");
const colorScheme = process.argv.includes("--dark") ? "dark" : "light";
const AGENTS = {
  phone:
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1",
  mac: "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
  desktop:
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
};
if (!path || !name || !(as in AGENTS)) {
  console.error(
    "usage: website-view.mjs <path> <evidence name> <phone|mac|desktop> [--signed-in] [--dark]",
  );
  process.exit(2);
}
const runs = join(REPO, ".verify");
const run = join(runs, readFileSync(join(runs, "latest"), "utf8").trim());
const state = JSON.parse(readFileSync(join(run, "state.json"), "utf8"));
if (!state.website) {
  console.error("website-view: the latest run isn't a website run (up --website)");
  process.exit(1);
}
const { chromium } = createRequire(join(REPO, "desktop", "package.json"))("playwright-core");
const viewport = as === "phone" ? { width: 390, height: 844 } : { width: 1440, height: 900 };
const browser = await chromium.connectOverCDP(`http://127.0.0.1:${state.cdpPort}`);
try {
  const context = signedIn
    ? browser.contexts()[0]
    : await browser.newContext({
        userAgent: AGENTS[as],
        viewport,
        isMobile: as === "phone",
        colorScheme,
      });
  const page = await context.newPage();
  await page.emulateMedia({ colorScheme });
  if (signedIn) {
    const devtools = await context.newCDPSession(page);
    await devtools.send("Emulation.setUserAgentOverride", { userAgent: AGENTS[as] });
    await page.setViewportSize(viewport);
  }
  const answer = await page.goto(state.website + path).catch((error) => {
    console.log(`went: ${error.message.split("\n")[0]}`);
    return null;
  });
  console.log(`status ${answer?.status() ?? "-"} at ${page.url()}`);
  console.log(`title ${await page.title()}`);
  console.log((await page.locator("body").innerText()).trim());
  for (const each of await page.locator("a, button").all()) {
    const href = (await each.getAttribute("href")) ?? "";
    console.log(`  ${await each.evaluate((n) => n.tagName.toLowerCase())} “${(await each.innerText()).trim()}” ${href}`);
  }
  const file = join(run, "evidence", `${name}.png`);
  mkdirSync(dirname(file), { recursive: true });
  await page.screenshot({ path: file, fullPage: true });
  console.log(file.slice(REPO.length + 1));
  await page.close();
  if (!signedIn) await context.close();
} finally {
  await browser.close();
}
