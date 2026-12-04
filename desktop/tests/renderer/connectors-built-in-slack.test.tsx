// Connecting Slack on a downloaded Atlas that carries Esoteria's desktop Slack app: the drawer
// offers Connect at once, as hosted Atlas does, with the user's own app made from the manifest
// tucked under "Use your own Slack app instead", which says why one might: it reads channel
// history faster. A token pasted there still connects the workspace.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { SIGN_IN_PAGES } from "./fake-connections";
import { openMainWindow, railTo, statuses } from "./open-main-window";

const TOKEN = "xoxp-1-own-token";

async function openSlack(engine: FakeEngine) {
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Connectors/);
  const add = await screen.findByRole("region", { name: "Add an app" });
  await page.user.click(await within(add).findByRole("button", { name: "Connect Slack" }));
  return { ...page, drawer: screen.getByRole("dialog", { name: "Connect Slack" }) };
}

describe("Connectors → Esoteria's built-in Slack app", () => {
  it("offers Connect at once, with the own app's manifest folded away until asked for", async () => {
    const engine = new FakeEngine();
    engine.offerBuiltInSlackApp();
    const { user, drawer } = await openSlack(engine);

    expect(within(drawer).getByRole("button", { name: "Connect Slack" })).toBeEnabled();
    const steps = within(drawer).getByRole("list", { name: "Making your Slack app" });
    expect(steps).not.toBeVisible();
    expect(within(drawer).getByLabelText("Manifest")).not.toBeVisible();

    await user.click(within(drawer).getByText("Use your own Slack app instead"));

    expect(steps).toBeVisible();
    expect(within(drawer).getByText(/reads channel history faster/)).toBeVisible();
    expect(within(drawer).getByLabelText("User OAuth Token")).toBeVisible();
  });

  it("Connect opens Slack's page in the browser", async () => {
    const engine = new FakeEngine();
    engine.offerBuiltInSlackApp();
    const { user, drawer, openSignIn } = await openSlack(engine);

    await user.click(within(drawer).getByRole("button", { name: "Connect Slack" }));

    await waitFor(() => expect(openSignIn).toHaveBeenCalledWith(`${SIGN_IN_PAGES.slack}?state=1`));
    expect(await within(drawer).findByText(/Finish signing in in your browser/)).toBeVisible();
  });

  it("a token pasted under the own app still connects the workspace", async () => {
    const engine = new FakeEngine();
    engine.offerBuiltInSlackApp();
    engine.acceptSlackToken(TOKEN, "priya@acme.com", "Priya", {
      name: "Acme",
      address: "acme.slack.com",
    });
    const { user, drawer } = await openSlack(engine);

    await user.click(within(drawer).getByText("Use your own Slack app instead"));
    await user.type(within(drawer).getByLabelText("User OAuth Token"), TOKEN);
    await user.click(within(drawer).getByRole("button", { name: "Connect with your token" }));

    await waitFor(() => expect(statuses()).toContain("Connected as priya@acme.com in Acme."));
    expect(engine.ownAppCalls).toEqual([`connect slack ${TOKEN}`]);
  });
});
