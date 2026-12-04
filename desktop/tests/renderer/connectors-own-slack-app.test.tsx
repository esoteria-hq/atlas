// Connecting Slack through the user's own Slack app, on an Atlas with no app of Esoteria's there (a
// Self-hosted Atlas), whose address Slack's sign-in can't come back to: Slack's drawer gives the
// steps, Slack's page, the manifest to copy or save to Downloads, and a masked field for the token
// the installed app shows; a token Atlas accepts connects the workspace, one it refuses says why.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { SLACK_MANIFEST } from "./fake-connections-engine";
import { openMainWindow, railTo, statuses } from "./open-main-window";

const TOKEN = "xoxp-1-own-token";

async function openSlack(engine: FakeEngine) {
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Connectors/);
  const add = await screen.findByRole("region", { name: "Add an app" });
  await page.user.click(await within(add).findByRole("button", { name: "Connect Slack" }));
  return { ...page, drawer: screen.getByRole("dialog", { name: "Connect Slack" }) };
}

describe("Connectors → the user's own Slack app", () => {
  it("gives the steps, Slack's page and the manifest to copy or download", async () => {
    const engine = new FakeEngine();
    engine.offerOwnSlackApp();
    const { user, drawer, computer } = await openSlack(engine);

    const steps = within(drawer).getByRole("list", { name: "Making your Slack app" });
    expect(within(steps).getAllByRole("listitem")[0]).toHaveTextContent("From a manifest");
    expect(within(drawer).getByLabelText("Manifest")).toHaveTextContent(
      '"token_rotation_enabled": false',
    );
    expect(within(drawer).getByLabelText("User OAuth Token")).toHaveAttribute("type", "password");

    await user.click(within(drawer).getByRole("button", { name: "Copy the manifest" }));
    expect(await navigator.clipboard.readText()).toBe(SLACK_MANIFEST);
    await user.click(
      within(drawer).getByRole("button", { name: "Save the manifest to Downloads" }),
    );
    await waitFor(() => expect(computer.downloads).toHaveLength(1));
    const [saved] = computer.downloads;
    expect(saved?.name).toBe("Slack app manifest.json");
    expect(new TextDecoder().decode(new Uint8Array(saved?.bytes ?? []))).toBe(SLACK_MANIFEST);
    await user.click(within(drawer).getByRole("button", { name: "Open Slack's page" }));
    expect(computer.linksOpened).toEqual(["https://api.slack.com/apps"]);
  });

  it("a pasted token Atlas accepts connects the workspace", async () => {
    const engine = new FakeEngine();
    engine.offerOwnSlackApp();
    engine.acceptSlackToken(TOKEN, "priya@acme.com", "Priya", {
      name: "Acme",
      address: "acme.slack.com",
    });
    const { user, drawer } = await openSlack(engine);

    await user.type(within(drawer).getByLabelText("User OAuth Token"), TOKEN);
    await user.click(within(drawer).getByRole("button", { name: "Connect Slack" }));

    await waitFor(() => expect(statuses()).toContain("Connected as priya@acme.com in Acme."));
    expect(engine.ownAppCalls).toEqual([`connect slack ${TOKEN}`]);
    expect(screen.queryByRole("dialog", { name: "Connect Slack" })).toBeNull();
  });

  it("a token Atlas refuses says Slack's reason, keeping the token typed", async () => {
    const engine = new FakeEngine();
    engine.offerOwnSlackApp();
    const { user, drawer } = await openSlack(engine);

    await user.type(within(drawer).getByLabelText("User OAuth Token"), "xoxp-wrong");
    await user.click(within(drawer).getByRole("button", { name: "Connect Slack" }));

    expect(await within(drawer).findByRole("alert")).toHaveTextContent(
      "Slack doesn't accept that token",
    );
    expect(within(drawer).getByLabelText("User OAuth Token")).toHaveValue("xoxp-wrong");
  });

  it("an Atlas with Slack's own client signs in, with no manifest", async () => {
    const { drawer } = await openSlack(new FakeEngine());

    expect(within(drawer).queryByLabelText("Manifest")).toBeNull();
    expect(within(drawer).queryByLabelText("User OAuth Token")).toBeNull();
    expect(within(drawer).getByRole("button", { name: "Connect Slack" })).toBeEnabled();
  });
});
