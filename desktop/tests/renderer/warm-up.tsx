// One pass over the main window before a file's first test.
// Each test file runs in a fresh process, so the window's code, jsdom's and Testing Library's run
// cold in its first test.
import { screen } from "@testing-library/react";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, reachAtlas } from "./open-main-window";
import { engineDoes, messageBox } from "./open-session";

/** The setup clears the page after. */
export async function warmUp(): Promise<void> {
  const engine = new FakeEngine();
  const { user } = await openMainWindow({ engine });
  reachAtlas();
  await user.type(messageBox(), "When does Acme renew?{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.delta("Acme renews on **14 March**.");
    run.complete();
  });
  await screen.findByRole("log", { name: "Messages" });
  screen.queryAllByRole("button", { name: /Acme/ });
}
