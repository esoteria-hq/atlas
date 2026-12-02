// A website run's own window as it stands, in the light or dark look its browser asks for
// (`up --website`; features/website.md, Invite in Settings):
//
//   node .claude/skills/verify-atlas/website-look.mjs <evidence name> light|dark
//
// Sets Chrome's prefers-color-scheme on the run's signed-in page, saves a screenshot to
// evidence/<evidence name>.png, and puts the page back to light, so later driving sees it as
// before.
import { mkdirSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const REPO = join(dirname(fileURLToPath(import.meta.url)), "../../..");
const [name, look] = process.argv.slice(2);
if (!name || (look !== "light" && look !== "dark")) {
  console.error("usage: website-look.mjs <evidence name> light|dark");
  process.exit(2);
}
const runs = join(REPO, ".verify");
const run = join(runs, readFileSync(join(runs, "latest"), "utf8").trim());
const state = JSON.parse(readFileSync(join(run, "state.json"), "utf8"));
if (!state.website) {
  console.error("website-look: the latest run isn't a website run (up --website)");
  process.exit(1);
}
const { chromium } = createRequire(join(REPO, "desktop", "package.json"))("playwright-core");
const browser = await chromium.connectOverCDP(`http://127.0.0.1:${state.cdpPort}`);
try {
  const page = browser.contexts()[0]?.pages().find((each) => each.url().startsWith(state.website));
  if (!page) throw new Error("the run's window isn't at its website");
  await page.emulateMedia({ colorScheme: look });
  await page.waitForTimeout(300);
  const file = join(run, "evidence", `${name}.png`);
  mkdirSync(dirname(file), { recursive: true });
  await page.screenshot({ path: file });
  console.log(`${look}: ${file}`);
  await page.emulateMedia({ colorScheme: "light" });
} finally {
  await browser.close();
}
