// One pass over the main window before a file's first test. Each test file runs in a fresh process,
// so the window's code, jsdom's and Testing Library's run cold in whichever test comes first: two
// to five times its warm time, which on a loaded machine alone took a first test past the
// five-second timeout. Paid here, in the file's setup, every test starts warm.
import { screen } from "@testing-library/react";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";
import { engineDoes, messageBox } from "./open-session";

/** Opens the window, asks Atlas something and reads the answer by role, as most tests do; the
 * setup clears the page after. */
export async function warmUp(): Promise<void> {
  const engine = new FakeEngine();
  const { user } = await openMainWindow({ engine });
  await user.type(messageBox(), "When does Acme renew?{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.delta("Acme renews on **14 March**.");
    run.complete();
  });
  await screen.findByRole("log", { name: "Messages" });
  // Names every button on the page once, the costliest query most tests make, so it is warm too.
  screen.queryAllByRole("button", { name: /Acme/ });
}
