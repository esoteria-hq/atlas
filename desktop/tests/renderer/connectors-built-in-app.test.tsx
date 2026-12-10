// Connecting Google on a downloaded Atlas that carries Esoteria's desktop app: the drawer offers
// Connect at once, as hosted Atlas does, with the user's own app tucked under "Use your own Google
// app instead"; an own app saved there signs in instead, and Change hands back to Atlas's app. With
// Atlas on another computer, Connect names the port of main's sign-in relay.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";
import { AGREE_GOOGLE, agreeToGoogle } from "./google-notice";

async function openGoogle(engine: FakeEngine, relay: number | null = null) {
  const page = await openMainWindow({ engine, bridge: { signInRelay: async () => relay } });
  await railTo(page.user, /^Connectors/);
  const add = await screen.findByRole("region", { name: "Add an app" });
  await page.user.click(await within(add).findByRole("button", { name: "Connect Google" }));
  return { ...page, drawer: screen.getByRole("dialog", { name: "Connect Google" }) };
}

describe("Connectors → Esoteria's built-in app", () => {
  it("offers Connect at once, with the own app's steps folded away until asked for", async () => {
    const engine = new FakeEngine();
    engine.offerBuiltInApp("google");
    const { user, drawer } = await openGoogle(engine);

    await waitFor(() =>
      expect(within(drawer).getByRole("button", { name: AGREE_GOOGLE })).toBeEnabled(),
    );
    const steps = within(drawer).getByRole("list", { name: "Making your Google app" });
    expect(steps).not.toBeVisible();

    await user.click(within(drawer).getByText("Use your own Google app instead"));

    expect(steps).toBeVisible();
    expect(within(drawer).getByRole("button", { name: "Save your Google app" })).toBeVisible();
  });

  it("Connect opens Google with the words about Atlas's own app", async () => {
    const engine = new FakeEngine();
    engine.offerBuiltInApp("google");
    const { user, drawer, openSignIn } = await openGoogle(engine);

    await agreeToGoogle(user, drawer);

    await waitFor(() =>
      expect(openSignIn).toHaveBeenCalledWith(
        "https://accounts.google.com/o/oauth2/v2/auth?state=1",
      ),
    );
    const waiting = await within(drawer).findByText(/Finish signing in in your browser/);
    expect(waiting).toHaveTextContent(
      "Pick your Google account, choose what Atlas may access, then press Continue.",
    );
    expect(waiting).not.toHaveTextContent("hasn't verified your app");
  });

  it("an own app saved instead signs in, and Change hands back to Atlas's app", async () => {
    const engine = new FakeEngine();
    engine.offerBuiltInApp("google");
    const { user, drawer } = await openGoogle(engine);

    await user.click(within(drawer).getByText("Use your own Google app instead"));
    await user.type(within(drawer).getByLabelText("Client ID"), "1234.apps.googleusercontent.com");
    await user.type(within(drawer).getByLabelText("Client secret"), "GOCSPX-own");
    await user.click(within(drawer).getByRole("button", { name: "Save your Google app" }));

    expect(await within(drawer).findByLabelText("Your Google app's client ID")).toHaveTextContent(
      "1234.apps.googleusercontent.com",
    );
    await waitFor(() =>
      expect(within(drawer).getByRole("button", { name: AGREE_GOOGLE })).toBeEnabled(),
    );
    expect(within(drawer).queryByText("Use your own Google app instead")).toBeNull();

    await user.click(within(drawer).getByRole("button", { name: "Change your Google app" }));

    expect(await within(drawer).findByText("Use your own Google app instead")).toBeVisible();
    await waitFor(() =>
      expect(within(drawer).getByRole("button", { name: AGREE_GOOGLE })).toBeEnabled(),
    );
    expect(engine.ownAppCalls).toEqual([
      "save google 1234.apps.googleusercontent.com GOCSPX-own",
      "remove google",
    ]);
  });

  it("with Atlas on another computer, Connect has its sign-in come back to main's relay", async () => {
    const engine = new FakeEngine();
    engine.offerBuiltInApp("google");
    const { user, drawer, openSignIn } = await openGoogle(engine, 53123);

    await agreeToGoogle(user, drawer);

    await waitFor(() => expect(openSignIn).toHaveBeenCalled());
    expect(
      engine.requests
        .filter((request) => request.method === "connection.start")
        .map((request) => request.params),
    ).toEqual([{ provider: "google", relay_port: 53123 }]);
  });
});
