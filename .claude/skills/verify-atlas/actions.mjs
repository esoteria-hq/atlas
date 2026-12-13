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
