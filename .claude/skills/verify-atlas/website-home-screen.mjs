// What a phone saving a website run's page to its home screen would read (`up --website`;
// features/website.md, Invite links):
//
//   node .claude/skills/verify-atlas/website-home-screen.mjs <path>
//
// Opens <path> in a fresh, signed-out browser at an iPhone's 390 px, prints the web app manifest
// Chrome found for it (its errors included) and the page's home-screen tags, then pinches to zoom
// and prints the page's zoom before and after: a page that can't be zoomed stays at 1.
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const REPO = join(dirname(fileURLToPath(import.meta.url)), "../../..");
const [path] = process.argv.slice(2);
if (!path) {
  console.error("usage: website-home-screen.mjs <path>");
  process.exit(2);
}
const runs = join(REPO, ".verify");
const run = join(runs, readFileSync(join(runs, "latest"), "utf8").trim());
const state = JSON.parse(readFileSync(join(run, "state.json"), "utf8"));
const { chromium } = createRequire(join(REPO, "desktop", "package.json"))("playwright-core");
const browser = await chromium.connectOverCDP(`http://127.0.0.1:${state.cdpPort}`);
try {
  const context = await browser.newContext({
    userAgent:
      "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1",
    viewport: { width: 390, height: 844 },
    isMobile: true,
    hasTouch: true,
  });
  const page = await context.newPage();
  await page.goto(state.website + path);
  const devtools = await context.newCDPSession(page);
  const manifest = await devtools.send("Page.getAppManifest");
  console.log(`manifest ${manifest.url}`);
  console.log(`  errors ${JSON.stringify(manifest.errors)}`);
  console.log(`  ${manifest.data}`);
  const tags = await page.locator("head meta, head link").evaluateAll((all) =>
    all.map((tag) => tag.outerHTML),
  );
  for (const tag of tags) console.log(`  ${tag}`);
  const zoom = () => page.evaluate(() => window.visualViewport?.scale ?? 1);
  console.log(`zoom before a pinch ${await zoom()}`);
  await devtools.send("Input.synthesizePinchGesture", { x: 195, y: 400, scaleFactor: 3 });
  console.log(`zoom after a pinch ${await zoom()}`);
  await context.close();
} finally {
  await browser.close();
}
