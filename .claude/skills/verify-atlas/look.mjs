#!/usr/bin/env node
// Looks at the whole app as a person would before shipping it: opens every page, window and chat
// card of a running verify run in the real app, wide and narrow and in each theme, takes its
// picture, and holds it to `look-rules.mjs`. A broken rule, an error in the console or a screen
// that wouldn't open fails it.
//
//   look.mjs [--only <regex>] [--themes Light,Dark,Obsidian] [--out <dir>]
//
// The run is the newest under `.verify/`, seeded by `look.sh`, which starts one, looks and ends it.
import { existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { join } from "node:path";
import process from "node:process";
import { lookOver } from "./look-rules.mjs";

const REPO = join(import.meta.dirname, "../../..");
const { chromium } = createRequire(join(REPO, "desktop/package.json"))("playwright-core");
const args = process.argv.slice(2);
const flag = (name) => (args.includes(name) ? args[args.indexOf(name) + 1] : null);
const only = flag("--only") ? new RegExp(flag("--only")) : null;
const themes = (flag("--themes") ?? "Light").split(",");

const runs = join(REPO, ".verify");
const run = readdirSync(runs)
  .filter((name) => /^20/.test(name) && existsSync(join(runs, name, "state.json")))
  .sort()
  .at(-1);
if (!run) throw new Error("No verify run is up: start one with look.sh.");
const state = JSON.parse(readFileSync(join(runs, run, "state.json"), "utf8"));
const out = flag("--out") ?? join(runs, run, "evidence", "look");
mkdirSync(out, { recursive: true });

const browser = await chromium.connectOverCDP(`http://127.0.0.1:${state.cdpPort}`);
const page = browser
  .contexts()
  .flatMap((context) => context.pages())
  .find((one) => /index\.html/.test(one.url()) && !/capsule/.test(one.url()));
page.setDefaultTimeout(4000);
const cdp = await page.context().newCDPSession(page);
const errors = new Set();
page.on("console", (line) => line.type() === "error" && errors.add(line.text().slice(0, 300)));
page.on("pageerror", (error) => errors.add(`uncaught: ${error.message}`));

const wait = (ms) => page.waitForTimeout(ms);
const rail = page.getByRole("navigation", { name: "Atlas" });
const main = page.getByRole("main");
const key = (name) => page.getByRole("button", { name }).first();
const find = async (words) => {
  await rail.getByRole("button", { name: "Search or ask" }).click();
  const search = page.getByRole("combobox", { name: "Search" });
  await search.fill(words);
  await page.getByRole("option", { name: new RegExp(`^${words}`) }).first().click();
  await search.waitFor({ state: "hidden" });
  await wait(250);
};
const setting = async (name) => {
  await find("Settings");
  await main.getByRole("tab", { name }).or(main.getByRole("button", { name })).first().click();
};
/** Starts a chat with words the card tour (`card_tour.py`) answers, and waits for `shows`. */
const ask = async (words, shows) => {
  await key("Start a new chat").click();
  await page.getByRole("textbox", { name: "Message Atlas" }).fill(words);
  await page.keyboard.press("Enter");
  await page.getByText(shows).first().waitFor({ timeout: 25_000 });
  await wait(600);
};

const PAGES = {
  Home: () => rail.getByRole("button", { name: "Home", exact: true }).click(),
  "Needs you": () => rail.getByRole("button", { name: /^Needs you/ }).click(),
  Plugins: () => rail.getByRole("button", { name: "Plugins", exact: true }).click(),
  ...Object.fromEntries(
    ["Work", "Sales", "Marketing", "Finance", "Operations", "Make", "People", "Calendar"]
      .concat(["Routines", "Library", "Documents", "Activity", "Connectors", "Settings"])
      .map((name) => [name, () => find(name)]),
  ),
};
const SETTINGS = Object.fromEntries(
  ["Rules", "Voice", "Models", "Spending", "Privacy and vault", "Computer"]
    .map((name) => [`Settings, ${name}`, () => setting(name)]),
);
const INSIDE = {
  "A person": async () => {
    await find("People");
    await main.getByRole("button", { name: /Priya Shah/ }).first().click();
  },
  "A meeting": async () => {
    await find("Calendar");
    await main.getByRole("button", { name: /Acme pilot sync/ }).first().click();
    await key("Open the meeting").click();
  },
  "A document": async () => {
    await find("Documents");
    await main.getByRole("button", { name: /Two renewals/ }).first().click();
  },
  "A piece": async () => {
    await find("Make");
    await main.getByRole("button", { name: /Q4 recap/ }).first().click();
  },
  "A teammate's chat": () => // Whatever the user calls the first one.
    rail.getByRole("list", { name: "Team" }).getByRole("button").first().click(),
  "A new chat": () => key("Start a new chat").click(),
  Code: () => rail.getByRole("button", { name: "Code", exact: true }).click(),
};
const WINDOWS = {
  ...(process.platform === "darwin" && {
    "Window, Polish dictation": async () => {
      await setting("Voice & keys");
      await key("Choose apps").click();
    },
  }),
  "Window, Open a repository": async () => {
    await INSIDE.Code();
    await rail.getByRole("button", { name: "Attach a repository" }).click();
  },
  "Window, Find a time": async () => {
    await find("Calendar");
    await key("New meeting").click();
  },
  "Window, New meeting": async () => {
    await find("Calendar");
    await key("New meeting").click();
    await key("Set the time by hand").click();
  },
  "Window, Pick a day": async () => {
    await WINDOWS["Window, New meeting"]();
    await key(/^Day, /).click();
  },
  "Window, Pick a time": async () => {
    await WINDOWS["Window, New meeting"]();
    await page.getByRole("combobox", { name: /^Ends/ }).click();
  },
  "Window, Add to People": async () => {
    await find("People");
    await key("Add someone").click();
  },
  "Window, Connect OpenRouter": async () => {
    await find("Make");
    await key(/^What to make/).click();
    await page.getByRole("menuitemradio", { name: "Picture", exact: true }).click();
    await key("Connect OpenRouter").click();
  },
  "Window, New teammate": () => key("Add a teammate").click(),
  "Window, About a teammate": async () => {
    await INSIDE["A teammate's chat"]();
    await key(/^About /).click();
  },
  "Menu in a window": async () => {
    await WINDOWS["Window, About a teammate"]();
    await key(/^More actions for /).click();
  },
  "Question over a window": async () => {
    await WINDOWS["Menu in a window"]();
    await page.getByRole("menuitem", { name: "Reset chat" }).click();
  },
  "Window, New skill": async () => {
    await find("Plugins");
    await main.getByRole("tab", { name: /Skills/ }).click();
    await key("New skill").click();
  },
  "Window, Manage an app": async () => {
    await find("Connectors");
    await main.getByRole("button", { name: /Manage/ }).nth(1).click();
  },
  "Window, Add a connector": async () => {
    await find("Connectors");
    await key("Add a connector").click();
  },
  "Window, New login": async () => {
    await setting("Privacy and vault");
    await main.getByRole("button", { name: "Add a login" }).click();
  },
  "Window, Change a routine": async () => {
    await find("Routines");
    await key(/Change it first/).click();
  },
  "Window, Sign out": async () => {
    await setting("You");
    await key("Sign out of Atlas").click();
  },
  "Search or ask": () => key("Search or ask").click(),
  "Search or ask, to ask": async () => {
    await key("Search or ask").click();
    await page.keyboard.press("Tab");
  },
  "Menu, what Atlas is doing": async () => {
    await find("People");
    // A press on Atlas opens the box; what they are doing is under a second press, or Down.
    await page.locator("[data-orb-seat] [data-page-orb]").click({ button: "right" });
    await page.getByRole("menu").waitFor();
  },
};
const CHATS = {
  "Chat, three cards": () =>
    ask(
      "Get the Acme pilot moving: email Priya, book the kickoff and note it on ENG-42",
      /comment on Pilot/,
    ),
  "Chat, meetings to change": () =>
    ask("Sort out my meetings this week", "Accept Fabrikam intro"),
  "Chat, a question": () => rail.getByRole("button", { name: /^Acme renewal/ }).click(),
  "Chat, three emails": () =>
    ask("Follow up with Priya, Sam and Nina on the proposal", "Send all 3"),
  "Chat, an app to connect": () => ask("Update the Acme deal in Nutshell", "Nutshell"),
  // Last: it holds the chat mid-reply, so the orb is at work from here on.
  "Chat, at work": async () => {
    await key("Start a new chat").click();
    await page
      .getByRole("textbox", { name: "Message Atlas" })
      .fill("Check where the Acme renewal stands");
    await page.keyboard.press("Enter");
    await page.locator('[data-page-orb="working"]').waitFor({ timeout: 25_000 });
    await wait(800);
  },
};

const failed = [];
/** Said as it is found, so a tour cut short still tells what it saw. */
const fail = (what) => {
  failed.push(what);
  console.log(what);
};
let looked = 0;
const slug = (name) => name.toLowerCase().replace(/\W+/g, "-");
async function look(name, open, theme, sizes) {
  if (only && !only.test(name)) return;
  looked += 1;
  try {
    for (let i = 0; i < 2; i += 1) await page.keyboard.press("Escape");
    const chats = rail.getByRole("button", { name: "Chat", exact: true });
    if ((await chats.getAttribute("aria-pressed")) !== "true") await chats.click();
    await open();
    await wait(350);
    for (const [width, height] of sizes) {
      await cdp.send("Emulation.setDeviceMetricsOverride", {
        width,
        height,
        deviceScaleFactor: 1,
        mobile: false,
      });
      await wait(250);
      // The orb is on its way to this page's box: let it get there.
      await page
        .locator("[data-orb-seat] [data-page-orb]")
        .waitFor({ state: "attached", timeout: 3000 })
        .catch(() => null);
      const file = `${slug(name)}-${theme.toLowerCase()}-${width}.png`;
      await page.screenshot({ path: join(out, file) });
      for (const what of await page.evaluate(lookOver, { shell: true }))
        fail(`${name}, ${theme}, ${width} px: ${what}`);
    }
  } catch (error) {
    await page.screenshot({ path: join(out, `${slug(name)}-didnt-open.png`) }).catch(() => null);
    fail(`${name}, ${theme}: didn't open: ${error.message.split("\n")[0]}`);
  } finally {
    await cdp.send("Emulation.clearDeviceMetricsOverride");
  }
}

// The window draws its rail once it has the engine; a slow machine takes a while.
await rail.getByRole("button", { name: /^Needs you/ }).waitFor({ timeout: 60_000 });
await wait(1000);
const WIDE = [1280, 800];
const NARROW = [840, 560];
for (const theme of themes) {
  for (let i = 0; i < 2; i += 1) await page.keyboard.press("Escape");
  await setting("You");
  await main.getByText(theme, { exact: true }).first().click();
  await wait(400);
  const first = theme === themes[0];
  const sizes = first ? [WIDE, NARROW] : [WIDE];
  for (const [name, open] of Object.entries({ ...PAGES, ...INSIDE, ...WINDOWS }))
    await look(name, open, theme, sizes);
  if (!first) continue;
  for (const [name, open] of Object.entries({ ...SETTINGS, ...CHATS }))
    await look(name, open, theme, sizes);
}
if (!looked) fail(`No screen's name matches ${only}.`);
for (const error of errors) fail(`console: ${error}`);
await browser.close();
writeFileSync(join(out, "found.txt"), `${failed.join("\n")}\n`);
console.log(
  failed.length
    ? `${failed.length} faults.`
    : `${looked} screens opened, and none broke a rule.`,
);
console.log(`Pictures: ${out}`);
process.exitCode = failed.length ? 1 : 0;
