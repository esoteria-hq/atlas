// Connecting GitHub on a downloaded Atlas that carries Esoteria's desktop GitHub app: Connect shows
// the code to type on GitHub's page, to copy, and opens that page only when the user asks; the
// drawer closes once GitHub says yes, says GitHub's no in plain words, and stops waiting when the
// code runs out.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { DEVICE_CODE } from "./fake-connections-engine";
import { openMainWindow, railTo, statuses } from "./open-main-window";

const comeBack = () =>
  act(async () => {
    fireEvent.focus(window);
  });

async function connectGitHub(engine: FakeEngine) {
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Connectors/);
  const add = await screen.findByRole("region", { name: "Add an app" });
  await page.user.click(await within(add).findByRole("button", { name: "Connect GitHub" }));
  const drawer = screen.getByRole("dialog", { name: "Connect GitHub" });
  await page.user.click(within(drawer).getByRole("button", { name: "Connect GitHub" }));
  return { ...page, drawer };
}

describe("Connectors → GitHub's code", () => {
  it("shows the code to copy, and opens GitHub's page only when asked", async () => {
    const engine = new FakeEngine();
    engine.offerGitHubByCode();
    const { user, drawer, openSignIn, computer } = await connectGitHub(engine);

    expect(await within(drawer).findByLabelText("Code for GitHub")).toHaveTextContent(DEVICE_CODE);
    expect(within(drawer).getByText(/Type this code on GitHub's page/)).toBeVisible();
    expect(openSignIn).not.toHaveBeenCalled();
    expect(computer.linksOpened).toEqual([]);

    await user.click(within(drawer).getByRole("button", { name: "Copy code" }));
    expect(await navigator.clipboard.readText()).toBe(DEVICE_CODE);
    expect(within(drawer).getByRole("button", { name: "Copied" })).toBeVisible();

    await user.click(within(drawer).getByRole("button", { name: "Open GitHub" }));
    expect(computer.linksOpened).toEqual(["https://github.com/login/device"]);
    expect(openSignIn).not.toHaveBeenCalled();
  });

  it("closes with the account once GitHub says yes", async () => {
    const engine = new FakeEngine();
    engine.offerGitHubByCode();
    const { drawer } = await connectGitHub(engine);
    await within(drawer).findByLabelText("Code for GitHub");

    engine.connectApp("github", "priya", "Priya");
    await comeBack();

    await waitFor(() => expect(statuses()).toContain("Connected as priya."));
    expect(screen.queryByRole("dialog", { name: "Connect GitHub" })).toBeNull();
  });

  it("says why when the code ran out or GitHub said no", async () => {
    const engine = new FakeEngine();
    engine.offerGitHubByCode();
    const { drawer } = await connectGitHub(engine);
    await within(drawer).findByLabelText("Code for GitHub");

    const said =
      "Not connected: the code ran out before it was entered on GitHub. Press Connect for a new one.";
    engine.signInProblem = { provider: "github", text: said, admin_link: null };
    await comeBack();

    expect(await within(drawer).findByText(said)).toBeVisible();
    expect(within(drawer).queryByLabelText("Code for GitHub")).toBeNull();
    expect(within(drawer).getByRole("button", { name: "Connect GitHub" })).toBeEnabled();
  });

  it("stops waiting when the code runs out, not after the browser sign-in's three minutes", async () => {
    const engine = new FakeEngine();
    engine.offerGitHubByCode(1);
    const { drawer } = await connectGitHub(engine);
    await within(drawer).findByLabelText("Code for GitHub");

    // The code lasts a second here, as GitHub's runs out: Atlas gives up then.
    await waitFor(() =>
      expect(statuses()).toContain(
        "Atlas stopped waiting for that sign-in. Nothing changed; press Connect to try again.",
      ),
    );
    expect(within(drawer).queryByLabelText("Code for GitHub")).toBeNull();
    expect(within(drawer).getByRole("button", { name: "Connect GitHub" })).toBeEnabled();
  });
});
