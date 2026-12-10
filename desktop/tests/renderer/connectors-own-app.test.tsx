// Connecting Google through the user's own app on a Self-hosted Atlas: the steps, the return
// address, the keys.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";
import { AGREE_GOOGLE, agreeToGoogle } from "./google-notice";

const RETURN_ADDRESS = "http://localhost:8700/oauth/callback";

async function openGoogle(engine: FakeEngine) {
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Connectors/);
  const add = await screen.findByRole("region", { name: "Add an app" });
  await page.user.click(await within(add).findByRole("button", { name: "Connect Google" }));
  return { ...page, drawer: screen.getByRole("dialog", { name: "Connect Google" }) };
}

describe("Connectors → the user's own app", () => {
  it("shows Google's steps, its page and the return address to copy, with no Connect until an app is saved", async () => {
    const engine = new FakeEngine();
    engine.offerOwnApp("google");
    const { user, drawer, computer } = await openGoogle(engine);

    const steps = within(drawer).getByRole("list", { name: "Making your Google app" });
    expect(within(steps).getAllByRole("listitem")[0]).toHaveTextContent(
      "In Google Cloud, create a project for Atlas",
    );
    expect(within(drawer).getByLabelText("Return address")).toHaveTextContent(RETURN_ADDRESS);
    expect(within(drawer).getByLabelText("Scopes")).toHaveTextContent("gmail.modify");
    expect(within(drawer).getByRole("button", { name: "Copy the return address" })).toBeEnabled();
    expect(within(drawer).queryByRole("button", { name: AGREE_GOOGLE })).toBeNull();

    await user.click(within(drawer).getByRole("button", { name: "Open Google's page" }));
    expect(computer.linksOpened).toEqual(["https://console.cloud.google.com/auth/clients"]);
  });

  it("saves the client ID and a masked secret, then Connect opens Google with the hint about the user's own app", async () => {
    const engine = new FakeEngine();
    engine.offerOwnApp("google");
    const { user, drawer, openSignIn } = await openGoogle(engine);

    const secret = within(drawer).getByLabelText("Client secret");
    expect(secret).toHaveAttribute("type", "password");
    await user.type(within(drawer).getByLabelText("Client ID"), "1234.apps.googleusercontent.com");
    await user.type(secret, "GOCSPX-own");
    await user.click(within(drawer).getByRole("button", { name: "Save your Google app" }));

    expect(await within(drawer).findByLabelText("Your Google app's client ID")).toHaveTextContent(
      "1234.apps.googleusercontent.com",
    );
    expect(engine.ownAppCalls).toEqual(["save google 1234.apps.googleusercontent.com GOCSPX-own"]);
    expect(drawer).not.toHaveTextContent("GOCSPX-own");
    await agreeToGoogle(user, drawer);
    await waitFor(() =>
      expect(openSignIn).toHaveBeenCalledWith(
        "https://accounts.google.com/o/oauth2/v2/auth?state=1",
      ),
    );
    const waiting = await within(drawer).findByText(/Finish signing in in your browser/);
    expect(waiting).toHaveTextContent("Google may warn that it hasn't verified your app");
    expect(waiting).not.toHaveTextContent("Pick your Google account");
  });

  it("says why Atlas refused the app, keeping what was typed", async () => {
    const engine = new FakeEngine();
    engine.offerOwnApp("google");
    const { user, drawer } = await openGoogle(engine);
    engine.connect("priya@acme.com");

    await user.type(within(drawer).getByLabelText("Client ID"), "1234");
    await user.type(within(drawer).getByLabelText("Client secret"), "GOCSPX-own");
    await user.click(within(drawer).getByRole("button", { name: "Save your Google app" }));

    expect(await within(drawer).findByRole("alert")).toHaveTextContent(
      "Disconnect your Google account first",
    );
    expect(within(drawer).getByLabelText("Client ID")).toHaveValue("1234");
  });

  it("Change forgets the saved app while nothing is connected, and asks for another", async () => {
    const engine = new FakeEngine();
    engine.offerOwnApp("google", "1234.apps.googleusercontent.com");
    const { user, drawer } = await openGoogle(engine);

    expect(within(drawer).getByLabelText("Your Google app's client ID")).toHaveTextContent(
      "1234.apps.googleusercontent.com",
    );
    await user.click(within(drawer).getByRole("button", { name: "Change your Google app" }));

    expect(
      await within(drawer).findByRole("button", { name: "Save your Google app" }),
    ).toBeVisible();
    expect(engine.ownAppCalls).toEqual(["remove google"]);
  });

  it("an Atlas with Google's own client shows no steps", async () => {
    const { drawer } = await openGoogle(new FakeEngine());

    expect(within(drawer).queryByRole("list", { name: "Making your Google app" })).toBeNull();
    await waitFor(() =>
      expect(within(drawer).getByRole("button", { name: AGREE_GOOGLE })).toBeEnabled(),
    );
  });
});
