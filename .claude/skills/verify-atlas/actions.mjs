// Explicit UI actions for verify-atlas; an action and its Undo share one attached page.
import { saidLine } from "./said-line.mjs";

function scopeOf(page, flags, fail) {
  if (!flags.in) return page;
  const split = flags.in.indexOf(":");
  if (split < 1) fail("--in takes <role>:<name>, e.g. navigation:Atlas");
  return page.getByRole(flags.in.slice(0, split), {
    name: flags.in.slice(split + 1), exact: true,
  });
}

export function actionTarget(page, role, name, flags, fail) {
  const root = scopeOf(page, flags, fail);
  const found = flags.label
    ? root.getByLabel(name, { exact: flags.exact })
    : root.getByRole(role, { name, exact: flags.exact });
  return flags.nth === undefined ? found : found.nth(Number(flags.nth));
}

// A target the page doesn't have is given up on once the page has been still this long.
const STILL_MS = 3000;
// While the page keeps changing, or Atlas is at work, a target may still come: Playwright's own wait.
const LONGEST_MS = 30_000;
const NAMES_SHOWN = 12;

/** Watches the page for what a user would see change; `still` says how long nothing has. */
async function watchPage(page) {
  const start = () =>
    page.evaluateHandle(() => {
      const watch = { at: performance.now() };
      new MutationObserver(() => (watch.at = performance.now())).observe(document, {
        subtree: true,
        childList: true,
        characterData: true,
        attributeFilter: ["aria-label", "aria-hidden", "aria-expanded", "disabled", "hidden", "open"],
      });
      return watch;
    });
  let watch = await start();
  return async () => {
    try {
      return await watch.evaluate((each) =>
        document.querySelector('[aria-busy="true"], [aria-label*="at work"]')
          ? 0
          : performance.now() - each.at,
      );
    } catch {
      // The page navigated or reloaded, which is a change.
      watch = await start().catch(() => watch);
      return 0;
    }
  };
}

/** The names the page has for `role`, from its accessibility tree, for a target it doesn't have. */
export function namesOf(tree, role) {
  const names = [...tree.matchAll(/^\s*- (?:'|")?([a-z]+) "((?:[^"\\]|\\.)*)"/gm)]
    .filter(([, each]) => each === role)
    .map(([, , name]) => name);
  return [...new Set(names)];
}

/** Resolves once `found` is on the page. A target that isn't there, on a page that has stopped
 * changing, isn't coming: this fails in seconds with the names the page does have, where the
 * action itself would wait out half a minute. `timeoutMs` (`--timeout`) waits that long whatever
 * the page does. */
export async function present(page, found, { role, name, timeoutMs, fail, stillMs = STILL_MS }) {
  if ((await found.count()) > 0) return;
  const began = Date.now();
  const still = await watchPage(page);
  for (;;) {
    if ((await found.count()) > 0) return;
    const waited = Date.now() - began;
    const over = timeoutMs === undefined
      ? waited >= LONGEST_MS || (waited >= stillMs && (await still()) >= stillMs)
      : waited >= timeoutMs;
    if (over) {
      const names = namesOf(await page.locator("body").ariaSnapshot(), role);
      const shown = names.slice(0, NAMES_SHOWN).map((each) => `"${each}"`).join(", ");
      const more = names.length > NAMES_SHOWN ? ` and ${names.length - NAMES_SHOWN} more` : "";
      return fail(
        `no ${role} "${name}" after ${Math.round(waited / 1000)} s` +
          `${timeoutMs === undefined ? " (--timeout <ms> waits longer)" : ""}; ` +
          (names.length ? `the page's ${role} names: ${shown}${more}` : `the page has no ${role} with a name`),
      );
    }
    await page.waitForTimeout(100);
  }
}

/** Click the target as the user does: the main button, or with `--right` the secondary one,
 * which opens a context menu (a chat's Rename and Delete in the rail). */
export function clickTarget(found, flags) {
  return flags.right ? found.click({ button: "right" }) : found.click();
}

/** Open a disclosure (`<details>`) by its summary's exact words, which no role names; a
 * disclosure already open stays open. Prints whether it is open after. */
export async function disclose(page, words, flags, fail) {
  const escaped = words.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const summary = scopeOf(page, flags, fail)
    .locator("summary")
    .filter({ hasText: new RegExp(`^\\s*${escaped}\\s*$`) });
  const open = () => summary.evaluate((node) => node.parentElement?.hasAttribute("open"));
  if (!(await open())) await summary.click();
  return (await open()) ? `opened “${words}”` : `“${words}” stayed closed`;
}

/** Press exactly this action's Undo without paying another CDP attachment's latency. */
export async function undoAfter(page, action, undoName = "Undo", undoIn, fail) {
  const root = undoIn ? scopeOf(page, { in: undoIn }, fail) : page;
  const undo = root.getByRole("button", { name: undoName, exact: true });
  if (await undo.isVisible())
    throw new Error(`Undo "${undoName}" is already visible; settle it before another action.`);
  await action();
  await undo.click({ timeout: 5000 });
}

/** The existing verify-only recognized-text path, never physical key or microphone proof. */
export async function sayToWindow(page, words, expectedApp) {
  const said = await page.evaluate(
    ({ spoken, expectedApp }) => window.atlas.verify?.say(spoken, expectedApp) ?? null,
    { spoken: words, expectedApp },
  );
  if (!said)
    throw new Error("this run's app has no say: down, then up again with --atlas-verify");
  return saidLine(said);
}

/** Set a native select by its visible option label, or fill the existing text field. */
export function setField(field, command, value) {
  return command === "select" ? field.selectOption({ label: value }) : field.fill(value);
}
