// `capsule`: show the capsule window a plain view, read its state, hold its press, or take its
// picture, through the app's verify calls (`up --atlas-verify`).
import { createRequire } from "node:module";
import { join, relative } from "node:path";
import { openAppPage } from "./app-page.mjs";

/** The plain views `capsule show` hands the capsule window (FIX-SPEC-PILL P0). */
const CAPSULE_VIEWS = {
  listening: { kind: "listening" },
  "listening-bead": { kind: "listening", bead: true },
  working: { kind: "working", going: true, line: "Checking your calendar" },
  answer: {
    kind: "answer",
    text: "Your next meeting is with Priya at 3 pm.",
    insertable: false,
    line: null,
  },
  notice: { kind: "notice", text: "Didn't catch that." },
  hidden: { kind: "hidden" },
};

export async function capsuleCommand({ state, args, withMain, evidencePath, fail, desktop, repo, timeoutMs }) {
  const [what, arg] = args;
  const capsulePage = () => {
    const { chromium } = createRequire(join(desktop, "package.json"))("playwright-core");
    return openAppPage({
      connect: () => chromium.connectOverCDP(`http://127.0.0.1:${state.cdpPort}`),
      find: (browser) => browser.contexts().flatMap((c) => c.pages()).find((p) => p.url().endsWith("#capsule")),
      missing: "the capsule's page isn't open",
      timeoutMs,
    }).catch((error) => fail(error.message));
  };
  if (what === "show" || what === "state") {
    if (what === "show" && !CAPSULE_VIEWS[arg])
      fail(`capsule show takes one of: ${Object.keys(CAPSULE_VIEWS).join(", ")}`);
    await withMain(state, async (page) => {
      const call = (fn, view) => page.evaluate(([f, v]) => window.atlas.verify?.[f]?.(v) ?? null, [fn, view]);
      const began = Date.now();
      let read = what === "show" ? await call("capsuleShow", CAPSULE_VIEWS[arg]) : await call("capsuleState");
      if (!read) fail("this run's app has no capsule calls: down, then up again with --atlas-verify");
      // Settled: shown at opacity 1 once its renderer drew it, or parked at 0 once its exit ran.
      const want = what === "show" ? (arg === "hidden" ? 0 : 1) : read.opacity;
      while (read.opacity !== want && Date.now() - began < 2_000) {
        await new Promise((r) => setTimeout(r, 20));
        read = await call("capsuleState");
      }
      const foot = read.bounds.y + read.bounds.height;
      const areaFoot = read.display.y + read.display.height;
      console.log(JSON.stringify({ ...read, settledMs: Date.now() - began, footOnWorkArea: foot === areaFoot }));
    });
  } else if (what === "pressing") {
    if (arg !== "on" && arg !== "off") fail("capsule pressing takes on or off");
    await withMain(state, (page) =>
      page.evaluate((down) => window.atlas.verify?.capsulePressing?.(down), arg === "on"),
    );
    console.log(`pressing ${arg}`);
  } else if (what === "holds") {
    // As if questions stood in the capsule: the window hides its say lines in place (P-R199 c).
    if (arg !== "on" && arg !== "off") fail("capsule holds takes on or off");
    await withMain(state, (page) =>
      page.evaluate((on) => window.atlas.verify?.capsuleHolds?.(on), arg === "on"),
    );
    console.log(`holds ${arg}`);
  } else if (what === "press") {
    // A key in the capsule's sheet, pressed by its name as the user clicks it (`Send`, `Close`).
    const name = args.slice(1).join(" ");
    if (!name) fail("capsule press needs a key's name");
    const { browser, page } = await capsulePage();
    try {
      await page.getByRole("button", { name, exact: true }).click({ timeout: 5_000 });
      console.log(`pressed “${name}” in the capsule`);
    } finally {
      await browser.close();
    }
  } else if (what === "screenshot") {
    const file = evidencePath(state, arg, ".png");
    const { browser, page } = await capsulePage();
    try {
      await page.screenshot({ path: file, omitBackground: true });
      console.log(relative(repo, file));
    } finally {
      await browser.close();
    }
  } else
    fail(
      "capsule needs show <state>, state, pressing on|off, holds on|off, press <key> or screenshot <feature>/<step>",
    );
}
