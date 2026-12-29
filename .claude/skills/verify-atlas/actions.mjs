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
// A page this new may still be waiting on the engine for what it shows, however still it looks.
const NEW_PAGE_MS = 15_000;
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
      return await watch.evaluate(
        (each, newFor) =>
          performance.now() < newFor ||
          document.querySelector('[aria-busy="true"], [aria-label*="at work"]')
            ? 0
            : performance.now() - each.at,
        NEW_PAGE_MS,
      );
    } catch {
      // The page navigated or reloaded, which is a change.
      watch = await start().catch(() => watch);
      return 0;
    }
  };
}

/** The names an accessibility tree has for `role`. */
export function namesOf(tree, role) {
  const names = [];
  for (const line of tree.split("\n")) {
    // A line YAML has to quote doubles its own single quotes.
    const quoted = /^\s*- '(.*)'(?::.*)?$/.exec(line);
    const said = quoted ? quoted[1].replaceAll("''", "'") : line.replace(/^\s*- /, "");
    const [, each, name] = /^([a-z]+) ("(?:[^"\\]|\\.)*")/.exec(said) ?? [];
    if (each === role) names.push(JSON.parse(name));
  }
  return [...new Set(names)];
}

/** What a missing target's failure says is there instead: the role's names in `scope` (`--in`), or
 * on the page. Nothing when the page can't be read, as while it reloads. */
async function namesThere(scope, role) {
  try {
    const names = namesOf(await scope.ariaSnapshot({ timeout: 2000 }), role);
    if (!names.length) return `; no ${role} there has a name`;
    const shown = names.slice(0, NAMES_SHOWN).map((each) => `"${each}"`).join(", ");
    const more = names.length > NAMES_SHOWN ? ` and ${names.length - NAMES_SHOWN} more` : "";
    return `; each ${role} there: ${shown}${more}`;
  } catch {
    return "";
  }
}

/** `--timeout` for an action: undefined when it isn't given. */
export function actionTimeout(given, fail) {
  if (given === undefined) return undefined;
  const ms = Number(given);
  if (given.trim() === "" || !Number.isFinite(ms) || ms < 0)
    fail(`--timeout takes milliseconds, not "${given}"`);
  return ms;
}

/** Resolves once `found` is on the page. A target that isn't there, on a page that has stopped
 * changing, isn't coming: this fails in seconds with the names that are there, where the action
 * itself would wait out half a minute. `timeoutMs` (`--timeout`) waits that long whatever the page
 * does. */
export async function present(page, found, { role, name, flags = {}, timeoutMs, fail, stillMs = STILL_MS }) {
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
      const scope = flags.in ? scopeOf(page, flags, fail) : page.locator("body");
      const place = flags.in ? ` in ${flags.in}` : "";
      const which = flags.nth === undefined ? "" : ` at --nth ${flags.nth}`;
      const longer = timeoutMs === undefined ? " (--timeout <ms> waits longer)" : "";
      return fail(
        `no ${role} "${name}"${which}${place} after ${Math.round(waited / 1000)} s${longer}` +
          (await namesThere(scope, role)),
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
