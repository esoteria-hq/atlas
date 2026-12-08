// `menu <item id> [chat=include|words|logs|cancel] [save=<evidence name>|cancel] [then=done|show|issue]`:
// choose an item of the app menu, which is the Mac's alone and out of CDP's reach, through the
// app's verify call (`up --atlas-verify`): the app chooses the item itself. Save a debug report…
// asks through native dialogs a run can't press, so the answers go with the choice: `save` names
// the zip in the run's evidence, and the command waits for what came of it.
import { resolve } from "node:path";

const ANSWERS = {
  chat: ["include", "words", "logs", "cancel"],
  then: ["done", "show", "issue"],
};

export async function menuCommand({ state, args, withMain, evidencePath, fail }) {
  const [id, ...given] = args;
  if (!id) fail("menu needs <item id> (help-debug-report)");
  const answers = given.length ? dialogAnswers(given, state, evidencePath, fail) : undefined;
  await withMain(state, async (page) => {
    const chose = await page.evaluate(
      ([item, answering]) => window.atlas.verify?.menuItem?.(item, answering) ?? null,
      [id, answers],
    );
    if (chose === null) fail("this run's app has no menu call: down, then up again with --atlas-verify");
    if (!chose) fail(`the app menu has no item ${id}`);
    console.log(typeof chose === "string" ? `chose ${id}: ${chose}` : `chose ${id}`);
  });
}

function dialogAnswers(given, state, evidencePath, fail) {
  const answers = {};
  for (const each of given) {
    const [name, value] = each.split("=", 2);
    if (name === "save") {
      answers.saveTo = value === "cancel" ? null : resolve(evidencePath(state, value, ".zip"));
    } else if (ANSWERS[name]?.includes(value)) {
      answers[name] = value;
    } else {
      fail(`menu doesn't know ${each}: chat=include|words|logs|cancel, save=<evidence name>|cancel, then=done|show|issue`);
    }
  }
  return answers;
}
